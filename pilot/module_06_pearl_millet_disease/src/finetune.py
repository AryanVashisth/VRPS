"""Module 6 v4.1: fine-tune the whole EfficientNet-B0 on the GPU.

train.py (v4.0) keeps the ImageNet backbone frozen and only fits a logistic
head. That is fast on CPU but weak on the small finger-millet classes
(Seedling blight, Wilt). This script trains every layer.

* Data: same dataset and leak-free train/val/test split as train.py (MILLET_V2).
* Train-time augmentation: random resized crop, flips, rotate 90/180/270,
  colour jitter. Val/test images get exactly the app preprocessing:
  resize to 224x224 (bilinear, no crop), /255.
* Loss: cross-entropy with "balanced" class weights and label smoothing 0.1.
  AdamW, warm-up then cosine LR, mixed precision on CUDA.
* The best epoch is picked by val macro F1. The test split is scored once, with
  the exported ONNX file.

ONNX contract is unchanged: input 'image' float32[N,3,224,224] in 0-1,
output 'probabilities' float32[N,8]; ImageNet normalisation is in the graph.

Run (GPU venv):  .venv\\Scripts\\python -m src.finetune
"""
from __future__ import annotations

import json
import math
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
import pandas as pd
import torch
import torchvision
from PIL import Image
from sklearn.metrics import ConfusionMatrixDisplay, classification_report, confusion_matrix, f1_score
from torchvision.transforms import v2

from .features import IMAGE_SIZE, image_array, load_rgb
from .train import (ART, CACHE, CLASSES, DATA, DEMO, DEMO_PER_CLASS, INDEX_CSV, LABELS, MEAN, MODEL_FILE,
                    MODULE_ID, OLD_MODELS, PROC, RES, SEED, SPLITS, STD, SUFFIXES, scores, sha256)

VERSION = "4.1.0"
EPOCHS = int(os.environ.get("M6_EPOCHS", 25))
BATCH = 32
LR = 1e-3
WARMUP = 2
LOAD_SIZE = 288  # train images are stored at this size, then randomly cropped to 224
CKPT = CACHE / "finetune_best.pt"


class Net(torch.nn.Module):
    """ImageNet-normalise + EfficientNet-B0 (all layers trained) + 8-way head; softmax only when exporting."""

    def __init__(self, n_classes: int) -> None:
        super().__init__()
        net = torchvision.models.efficientnet_b0(weights=torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1)
        net.classifier[1] = torch.nn.Linear(net.classifier[1].in_features, n_classes)
        self.net = net
        self.register_buffer("mean", torch.tensor(MEAN).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(STD).view(1, 3, 1, 1))
        self.softmax = False

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        logits = self.net((x - self.mean) / self.std)
        return torch.softmax(logits, dim=1) if self.softmax else logits


def list_images() -> pd.DataFrame:
    rows = []
    for split in SPLITS:
        for cid, (_, folder, _) in CLASSES.items():
            for p in sorted((DATA / split / folder).glob("*")):
                if p.is_file() and p.suffix.lower() in SUFFIXES:
                    rows.append({"split": split, "image": p.name, "class_dir": folder.lower(),
                                 "label_id": cid, "aug": 0, "_path": str(p)})
    if not rows:
        raise SystemExit(f"Dataset not found or empty: {DATA}. Set MILLET_V2.")
    return pd.DataFrame(rows)


def load_uint8(paths, size: int) -> torch.Tensor:
    """Decode + squash-resize (same as the app) in threads -> uint8[N,3,size,size]."""
    def one(p):
        img = load_rgb(p).resize((size, size), Image.BILINEAR)
        return np.asarray(img, dtype=np.uint8).transpose(2, 0, 1)

    with ThreadPoolExecutor(8) as ex:
        return torch.from_numpy(np.stack(list(ex.map(one, paths))))


class TrainSet(torch.utils.data.Dataset):
    def __init__(self, x: torch.Tensor, y: np.ndarray) -> None:
        self.x, self.y = x, torch.from_numpy(y)
        self.tf = v2.Compose([
            v2.RandomResizedCrop(IMAGE_SIZE, scale=(0.5, 1.0), ratio=(0.75, 1.33), antialias=True),
            v2.RandomHorizontalFlip(), v2.RandomVerticalFlip(),
            v2.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.25, hue=0.03),
        ])

    def __len__(self) -> int:
        return len(self.y)

    def __getitem__(self, i):
        img = self.tf(self.x[i])
        k = int(torch.randint(0, 4, ()).item())
        if k:
            img = torch.rot90(img, k, dims=(1, 2))
        return img, self.y[i]


@torch.no_grad()
def predict(model: Net, x: torch.Tensor, device: str) -> np.ndarray:
    model.eval()
    out = []
    for i in range(0, len(x), 128):
        xb = x[i:i + 128].to(device, non_blocking=True).float() / 255
        with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
            out.append(torch.softmax(model(xb).float(), 1).cpu().numpy())
    return np.concatenate(out)


def main() -> None:
    for d in (ART, RES, PROC, CACHE, DEMO):
        d.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {torch.cuda.get_device_name(0) if device == 'cuda' else 'cpu (slow!)'}", flush=True)

    df = list_images()
    y = df["label_id"].to_numpy()
    idx = {s: np.where(df["split"].to_numpy() == s)[0] for s in SPLITS}
    t0 = time.time()
    x_tr = load_uint8(df["_path"].iloc[idx["train"]], LOAD_SIZE)
    x_va = load_uint8(df["_path"].iloc[idx["val"]], IMAGE_SIZE)
    print(f"loaded {len(df)} images in {time.time() - t0:.0f}s", flush=True)
    y_tr, y_va, y_te = y[idx["train"]], y[idx["val"]], y[idx["test"]]

    counts = np.bincount(y_tr, minlength=len(LABELS))
    weights = torch.tensor(len(y_tr) / (len(LABELS) * counts), dtype=torch.float32, device=device)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights, label_smoothing=0.1)
    g = torch.Generator().manual_seed(SEED)
    loader = torch.utils.data.DataLoader(TrainSet(x_tr, y_tr), batch_size=BATCH, shuffle=True,
                                         drop_last=True, generator=g, num_workers=0, pin_memory=device == "cuda")

    model = Net(len(LABELS)).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
    steps = EPOCHS * len(loader)
    warm = WARMUP * len(loader)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / (steps - warm))))
    scaler = torch.amp.GradScaler(enabled=device == "cuda")

    best_f1, best_epoch, history = -1.0, -1, []
    for epoch in range(1, EPOCHS + 1):
        model.train()
        t0, total = time.time(), 0.0
        for xb, yb in loader:
            xb = xb.to(device, non_blocking=True).float() / 255
            yb = yb.to(device, non_blocking=True)
            with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
                loss = loss_fn(model(xb), yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            total += loss.item()
        va_pred = predict(model, x_va, device).argmax(1)
        f1 = f1_score(y_va, va_pred, average="macro")
        acc = float(np.mean(va_pred == y_va))
        history.append({"epoch": epoch, "loss": round(total / len(loader), 4), "val_acc": round(acc, 4),
                        "val_macro_f1": round(float(f1), 4)})
        flag = ""
        if f1 > best_f1:
            best_f1, best_epoch, flag = float(f1), epoch, "  *best*"
            torch.save(model.state_dict(), CKPT)
        print(f"epoch {epoch:2d}/{EPOCHS}  loss {total / len(loader):.3f}  val acc {acc:.3f}  "
              f"val macro F1 {f1:.3f}  ({time.time() - t0:.0f}s){flag}", flush=True)

    model.load_state_dict(torch.load(CKPT, map_location=device))
    va_pred = predict(model, x_va, device).argmax(1)
    val_metrics = scores(y_va, va_pred)
    del x_tr

    # export on CPU, fp32, softmax inside the graph
    model = model.cpu().eval()
    model.softmax = True
    onnx_path = ART / MODEL_FILE
    torch.onnx.export(model, torch.zeros(1, 3, IMAGE_SIZE, IMAGE_SIZE), str(onnx_path),
                      input_names=["image"], output_names=["probabilities"],
                      dynamic_axes={"image": {0: "n"}, "probabilities": {0: "n"}},
                      opset_version=17, dynamo=False)
    for old in OLD_MODELS:
        (ART / old).unlink(missing_ok=True)

    # test: run the exported ONNX file on every test image, exactly as an app would
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    test_paths = df["_path"].iloc[idx["test"]].tolist()
    test_proba = np.concatenate([
        sess.run(None, {"image": np.stack([image_array(p) for p in test_paths[i:i + 64]])})[0]
        for i in range(0, len(test_paths), 64)])
    test_pred = test_proba.argmax(1)
    with torch.no_grad():
        torch_pred = model(torch.from_numpy(np.stack([image_array(p) for p in test_paths[:200]]))).argmax(1).numpy()
    test_metrics = scores(y_te, test_pred)
    test_metrics["onnx_torch_agreement"] = round(float(np.mean(torch_pred == test_pred[:200])), 4)

    names = [LABELS[i] for i in sorted(LABELS)]
    test_report = classification_report(y_te, test_pred, labels=sorted(LABELS), target_names=names,
                                        digits=3, zero_division=0)
    val_report = classification_report(y_va, va_pred, labels=sorted(LABELS), target_names=names,
                                       digits=3, zero_division=0)
    cm = confusion_matrix(y_te, test_pred, labels=sorted(LABELS))

    fig, ax = plt.subplots(figsize=(9, 8))
    ConfusionMatrixDisplay(cm, display_labels=names).plot(ax=ax, cmap="Blues", colorbar=False)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.set_title(f"Module 6 v{VERSION} millet disease, test set ({len(y_te)} images)\n"
                 f"fine-tuned EfficientNet-B0, accuracy {test_metrics['accuracy']:.3f}, "
                 f"macro F1 {test_metrics['macro_f1']:.3f}")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    # index and per-image test predictions (the evaluator re-scores from these when the dataset is absent)
    df.drop(columns="_path").to_csv(INDEX_CSV, index=False)
    te_df = df.iloc[idx["test"]].drop(columns=["_path", "aug"]).assign(
        pred_id=test_pred, confidence=test_proba.max(1).round(4))
    te_df.to_csv(RES / "test_predictions.csv", index=False)

    for old in DEMO.glob("*"):
        old.unlink()
    for cid in sorted(LABELS):
        ok = [i for i, t, p in zip(idx["test"], y_te, test_pred) if t == cid and p == cid][:DEMO_PER_CLASS]
        for i in ok:
            r = df.iloc[i]
            shutil.copy2(r["_path"], DEMO / f"{r['class_dir']}__test__{r['image']}")

    split_counts = df.groupby(["label_id", "split"]).size().unstack()[list(SPLITS)]
    schema = {
        "module": MODULE_ID, "version": VERSION, "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "ONNX takes the image. Open as RGB, resize to 224x224 (bilinear, no crop), /255, CHW. "
                    "ImageNet normalisation is inside the graph.",
            "input_tensor": f"float32[1,3,{IMAGE_SIZE},{IMAGE_SIZE}] (name 'image', values 0-1)",
            "output_tensor": f"float32[1,{len(LABELS)}] (name 'probabilities', label order below)",
            "model_file": MODEL_FILE,
        },
        "input_type": "image",
        "labels": [{"id": k, "name": n, "class_dir": f.lower(), "scientific": s}
                   for k, (n, f, s) in CLASSES.items()],
        "preprocessing": {
            "image": f"EXIF-rotate, RGB, resize {IMAGE_SIZE}x{IMAGE_SIZE} bilinear, /255, HWC->CHW",
            "bundled_in_onnx": ["ImageNet mean/std normalisation", "EfficientNet-B0 (fine-tuned, all layers)",
                                "8-class linear head", "softmax"],
        },
        "train": {
            "seed": SEED, "algorithm": "EfficientNet-B0 fine-tuned end to end (ImageNet start)",
            "dataset": "Millet Disease Image Dataset v2 (finger millet / ragi + pearl millet, 7,484 images)",
            "epochs": EPOCHS, "best_epoch": best_epoch, "batch": BATCH, "optimizer": f"AdamW lr {LR}, wd 1e-4",
            "schedule": f"{WARMUP} warm-up epochs, then cosine", "loss": "cross-entropy, balanced class weights, "
                                                                        "label smoothing 0.1",
            "augmentation": "train only: random resized crop (50-100%), h/v flip, rotate 90/180/270, colour jitter",
            "mixed_precision": device == "cuda",
            "class_counts": {LABELS[int(k)]: {s: int(v) for s, v in row.items()}
                             for k, row in split_counts.iterrows()},
            "split": "dataset's own leak-free train/val/test split (grouped by leaf)",
            "model_selection": "best epoch by val macro F1; test scored once with the exported ONNX",
            "crops": "finger millet (ragi) and pearl millet mixed; Mottle streak, Seedling blight and Wilt "
                     "are ragi web images",
        },
        "metrics_val": val_metrics,
        "metrics_test": test_metrics,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2))
    (ART / "labels.json").write_text(json.dumps(LABELS, indent=2))
    (ART / "manifest.json").write_text(json.dumps({
        "module": MODULE_ID, "version": VERSION,
        MODEL_FILE: sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dataset": INDEX_CSV.relative_to(INDEX_CSV.parents[2]).as_posix(),
        "dataset_rows": int(len(df)),
    }, indent=2))
    (RES / "metrics.json").write_text(json.dumps(
        {"test": test_metrics, "val": val_metrics, "best_epoch": best_epoch, "history": history,
         "test_classification_report": test_report, "val_classification_report": val_report,
         "test_confusion_matrix": {"labels": names, "rows_true_cols_pred": cm.tolist()}}, indent=2))
    (RES / "classification_report.txt").write_text(
        f"Test set (exported ONNX, best epoch {best_epoch} by val macro F1)\n" + test_report
        + "\nVal set\n" + val_report)
    print("Val\n" + val_report)
    print("Test\n" + test_report)
    print(json.dumps({"best_epoch": best_epoch, "val": val_metrics, "test": test_metrics}, indent=2))


if __name__ == "__main__":
    main()
