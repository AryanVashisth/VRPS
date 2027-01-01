"""Train Module 6 v5: ConvNeXt-V2 fine-tuned end to end, exported as one ONNX file.

Data (M6_DATA, or MILLET_V2 for the old name): a folder in one of two layouts.

  A) Split already made (preferred, keep copies of one leaf in one split):
       <data>/train/<Class>/*.jpg
       <data>/val/<Class>/*.jpg      (also "valid" / "validation"; optional)
       <data>/test/<Class>/*.jpg     (optional)
     A missing val or test split is carved from train (15% each, stratified).
  B) One folder per class:  <data>/<Class>/*.jpg
     Split 70/15/15 at random (stratified). Rotated or flipped copies of one
     leaf can then land in different splits and make the scores look too good.

Classes are the class folder names (sorted, case ignored), so a dataset with
other diseases works without code changes. Known folder names get the display
names and causal agents in KNOWN below.

Model: timm ConvNeXt-V2 (M6_BACKBONE, default convnextv2_nano, FCMAE + ImageNet-22k
-> 1k weights), every layer trained. AdamW (backbone lr 1e-4, head 1e-3, wd 0.05),
warm-up then cosine, drop path 0.1, cross-entropy with balanced class weights and
label smoothing 0.1, mixed precision on CUDA. Train-time augmentation: random
resized crop, flips, rotate 90/180/270, colour jitter. The best epoch by val
macro F1 is kept (early stop after M6_PATIENCE epochs without gain). Test is
scored once, with the exported ONNX file, exactly as an app runs it.

ONNX contract (same as v3/v4, so the apps need no change): input 'image'
float32[N,3,224,224], RGB 0-1; output 'probabilities' float32[N,classes].
Normalisation and softmax are inside the graph.

Run (GPU venv):  .venv\\Scripts\\python -m src.train
Env: M6_DATA, M6_BACKBONE, M6_EPOCHS (30), M6_BATCH (32), M6_PATIENCE (8).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
import pandas as pd
import timm
import torch
from PIL import Image
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split
from torchvision.transforms import v2

from .features import IMAGE_SIZE, image_array, load_rgb

ROOT = Path(__file__).resolve().parents[1]
PROC, ART, RES, DEMO = (ROOT / "data/processed", ROOT / "artifacts", ROOT / "results", ROOT / "data/demo_images")
CACHE = ROOT / "data" / "cache"
DATA = Path(os.environ.get("M6_DATA") or os.environ.get("MILLET_V2")
            or Path.home() / "Downloads" / "millet_disease_dataset")
MODULE_ID = "module_06_pearl_millet_disease"
VERSION = "5.0.0"
MODEL_FILE = "disease_v5.onnx"
INDEX_CSV = PROC / "millet_images_v5.csv"
CKPT = CACHE / "convnextv2_best.pt"

BACKBONE = os.environ.get("M6_BACKBONE", "convnextv2_nano.fcmae_ft_in22k_in1k")
EPOCHS = int(os.environ.get("M6_EPOCHS", 30))
BATCH = int(os.environ.get("M6_BATCH", 32))
PATIENCE = int(os.environ.get("M6_PATIENCE", 8))
LR_BACKBONE, LR_HEAD, WEIGHT_DECAY = 1e-4, 1e-3, 0.05
WARMUP = 2
DROP_PATH = 0.1
LOAD_SIZE = 256  # train images are kept at this size in memory, then randomly cropped to 224
SEED = 42
SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = ("train", "val", "test")
SPLIT_ALIASES = {"train": ("train", "training"), "val": ("val", "valid", "validation"), "test": ("test", "testing")}
HOLDOUT = 0.15
DEMO_PER_CLASS = 2
GITHUB_LIMIT_MB = 100

# normalised folder name -> (display name, causal agent)
KNOWN = {
    "blast": ("Blast", "Magnaporthe grisea (Pyricularia)"),
    "downy mildew": ("Downy mildew", "Sclerospora graminicola"),
    "healthy": ("Healthy", "none"),
    "mottle streak": ("Mottle streak", "virus (finger millet mottle streak)"),
    "rust": ("Rust", "Puccinia substriata (pearl millet) / Uromyces eragrostidis (finger millet)"),
    "seedling blight": ("Seedling blight", "not given by the source"),
    "smut": ("Smut", "Moesziomyces penicillariae (pearl millet)"),
    "wilt": ("Wilt", "not given by the source"),
    "ergot": ("Ergot", "Claviceps fusiformis"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(name: str) -> str:
    return " ".join(name.replace("_", " ").replace("-", " ").lower().split())


def class_info(folder: str) -> tuple[str, str]:
    """Folder name -> (display name, causal agent). Display name lowercased == folder with '_' -> ' '."""
    key = norm(folder)
    return KNOWN.get(key, (key.capitalize(), "not given"))


def images_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES)


def class_dirs(base: Path) -> dict[str, Path]:
    """norm(name) -> folder, for sub-folders that hold images."""
    out = {}
    for d in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if d.is_dir() and images_in(d):
            out[norm(d.name)] = d
    return out


def find_split(name: str) -> Path | None:
    for alias in SPLIT_ALIASES[name]:
        for d in DATA.iterdir():
            if d.is_dir() and d.name.lower() == alias:
                return d
    return None


def collect_images() -> tuple[pd.DataFrame, dict, str]:
    """-> (rows with split/label_id/_path, {label_id: (name, folder, agent)}, how the split was made)."""
    if not DATA.is_dir():
        raise SystemExit(f"Dataset not found: {DATA}\nSet M6_DATA to the dataset folder (see the top of src/train.py).")
    found = {s: find_split(s) for s in SPLITS}
    if found["train"] is not None:
        per_split = {s: class_dirs(d) for s, d in found.items() if d is not None}
        keys = list(per_split["train"])
        for s, dirs in per_split.items():
            extra = set(dirs) - set(keys)
            if extra:
                raise SystemExit(f"Classes in {s}/ but not in train/: {sorted(extra)}")
        how = "dataset's own " + "/".join(s for s in SPLITS if found[s] is not None) + " split"
    else:
        per_split = {"all": class_dirs(DATA)}
        keys = list(per_split["all"])
        how = "random stratified 70/15/15 split (dataset had no train/ folder)"
    if len(keys) < 2:
        raise SystemExit(f"Need at least 2 class folders with images under {DATA}; found {keys}")

    classes = {}
    for cid, key in enumerate(keys):
        folder = (per_split.get("train") or per_split["all"])[key].name
        name, agent = class_info(folder)
        classes[cid] = (name, folder, agent)
    lookup = {key: cid for cid, key in enumerate(keys)}

    rows = []
    for split, dirs in per_split.items():
        for key, d in dirs.items():
            cid = lookup[key]
            for p in images_in(d):
                rows.append({"split": split, "image": p.name, "class_dir": classes[cid][1].lower(),
                             "label_id": cid, "_path": str(p)})
    df = pd.DataFrame(rows)

    # carve any missing split out of the pool, stratified by class
    pool = "train" if found["train"] is not None else "all"
    missing = [s for s in ("val", "test") if pool == "all" or found[s] is None]
    if missing:
        frac = HOLDOUT * len(missing)
        idx = df.index[df["split"] == pool].to_numpy()
        keep, held = train_test_split(idx, test_size=frac, random_state=SEED, stratify=df.loc[idx, "label_id"])
        df.loc[keep, "split"] = "train"
        if len(missing) == 2:
            a, b = train_test_split(held, test_size=0.5, random_state=SEED, stratify=df.loc[held, "label_id"])
            df.loc[a, "split"], df.loc[b, "split"] = "val", "test"
        else:
            df.loc[held, "split"] = missing[0]
        if pool == "train":
            how += f"; {' and '.join(missing)} carved from train ({int(HOLDOUT * 100)}% each, stratified)"

    counts = df.pivot_table(index="label_id", columns="split", values="image", aggfunc="count")
    counts = counts.reindex(columns=list(SPLITS)).fillna(0).astype(int)
    counts.index = [classes[i][0] for i in counts.index]
    print(f"Data: {DATA}\nSplit: {how}\n{counts.to_string()}\n", flush=True)
    for s in SPLITS:
        if not (df["split"] == s).any():
            raise SystemExit(f"Split '{s}' is empty")
    return df.reset_index(drop=True), classes, how


class Net(torch.nn.Module):
    """Normalise + ConvNeXt-V2 (all layers trained) + linear head; softmax only when exporting."""

    def __init__(self, n_classes: int, pretrained: bool = True) -> None:
        super().__init__()
        self.net = timm.create_model(BACKBONE, pretrained=pretrained, num_classes=n_classes,
                                     drop_path_rate=DROP_PATH)
        cfg = self.net.pretrained_cfg
        self.mean_std = (list(cfg.get("mean", (0.485, 0.456, 0.406))), list(cfg.get("std", (0.229, 0.224, 0.225))))
        self.register_buffer("mean", torch.tensor(self.mean_std[0]).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(self.mean_std[1]).view(1, 3, 1, 1))
        self.softmax = False

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        logits = self.net((x - self.mean) / self.std)
        return torch.softmax(logits, dim=1) if self.softmax else logits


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
    for i in range(0, len(x), 64):
        xb = x[i:i + 64].to(device, non_blocking=True).float() / 255
        with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
            out.append(torch.softmax(model(xb).float(), 1).cpu().numpy())
    return np.concatenate(out)


def scores(y, pred) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
    return {"accuracy": round(float(accuracy_score(y, pred)), 4), "macro_precision": round(float(p), 4),
            "macro_recall": round(float(r), 4), "macro_f1": round(float(f1), 4)}


def main() -> None:
    for d in (ART, RES, PROC, CACHE, DEMO):
        d.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"device: {torch.cuda.get_device_name(0) if device == 'cuda' else 'cpu (slow!)'}", flush=True)
    print(f"backbone: {BACKBONE}", flush=True)

    df, classes, split_how = collect_images()
    labels = {k: v[0] for k, v in classes.items()}
    n_cls = len(labels)
    y = df["label_id"].to_numpy()
    idx = {s: np.where(df["split"].to_numpy() == s)[0] for s in SPLITS}
    t0 = time.time()
    x_tr = load_uint8(df["_path"].iloc[idx["train"]], LOAD_SIZE)
    x_va = load_uint8(df["_path"].iloc[idx["val"]], IMAGE_SIZE)
    print(f"loaded {len(idx['train']) + len(idx['val'])} train/val images in {time.time() - t0:.0f}s", flush=True)
    y_tr, y_va, y_te = y[idx["train"]], y[idx["val"]], y[idx["test"]]

    counts = np.bincount(y_tr, minlength=n_cls)
    weights = torch.tensor(len(y_tr) / (n_cls * np.maximum(counts, 1)), dtype=torch.float32, device=device)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights, label_smoothing=0.1)
    g = torch.Generator().manual_seed(SEED)
    loader = torch.utils.data.DataLoader(TrainSet(x_tr, y_tr), batch_size=min(BATCH, len(y_tr)), shuffle=True,
                                         drop_last=True, generator=g, num_workers=0, pin_memory=device == "cuda")

    model = Net(n_cls).to(device).to(memory_format=torch.channels_last)
    head = set(id(p) for p in model.net.get_classifier().parameters())
    opt = torch.optim.AdamW([
        {"params": [p for p in model.parameters() if id(p) not in head], "lr": LR_BACKBONE},
        {"params": [p for p in model.parameters() if id(p) in head], "lr": LR_HEAD},
    ], weight_decay=WEIGHT_DECAY)
    steps = EPOCHS * len(loader)
    warm = min(WARMUP * len(loader), max(1, steps - 1))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    scaler = torch.amp.GradScaler(enabled=device == "cuda")

    best_f1, best_epoch, history = -1.0, -1, []
    for epoch in range(1, EPOCHS + 1):
        model.train()
        t0, total = time.time(), 0.0
        for xb, yb in loader:
            xb = (xb.to(device, non_blocking=True).float() / 255).contiguous(memory_format=torch.channels_last)
            yb = yb.to(device, non_blocking=True)
            with torch.autocast(device_type=device, dtype=torch.float16, enabled=device == "cuda"):
                loss = loss_fn(model(xb), yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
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
        if epoch - best_epoch >= PATIENCE:
            print(f"no val gain for {PATIENCE} epochs, stopping", flush=True)
            break

    model.load_state_dict(torch.load(CKPT, map_location=device))
    va_pred = predict(model, x_va, device).argmax(1)
    val_metrics = scores(y_va, va_pred)
    del x_tr

    # export on CPU, fp32, softmax inside the graph; drop any older model so the apps find only this one
    model = model.cpu().to(memory_format=torch.contiguous_format).eval()
    model.softmax = True
    onnx_path = ART / MODEL_FILE
    torch.onnx.export(model, torch.zeros(1, 3, IMAGE_SIZE, IMAGE_SIZE), str(onnx_path),
                      input_names=["image"], output_names=["probabilities"],
                      dynamic_axes={"image": {0: "n"}, "probabilities": {0: "n"}},
                      opset_version=17, dynamo=False)
    for old in ART.glob("*.onnx"):
        if old.name != MODEL_FILE:
            old.unlink()
    size_mb = onnx_path.stat().st_size / 2**20
    if size_mb > GITHUB_LIMIT_MB:
        print(f"WARNING: {MODEL_FILE} is {size_mb:.0f} MB; GitHub refuses files over {GITHUB_LIMIT_MB} MB.")

    # test: run the exported ONNX file on every test image, exactly as an app would
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    test_paths = df["_path"].iloc[idx["test"]].tolist()
    test_proba = np.concatenate([
        sess.run(None, {"image": np.stack([image_array(p) for p in test_paths[i:i + 32]])})[0]
        for i in range(0, len(test_paths), 32)])
    test_pred = test_proba.argmax(1)
    with torch.no_grad():
        check = np.stack([image_array(p) for p in test_paths[:100]])
        torch_proba = model(torch.from_numpy(check)).numpy()
    test_metrics = scores(y_te, test_pred)
    test_metrics["onnx_torch_agreement"] = round(float(np.mean(torch_proba.argmax(1) == test_pred[:100])), 4)
    test_metrics["onnx_torch_max_prob_diff"] = float(f"{np.abs(torch_proba - test_proba[:100]).max():.2e}")

    names = [labels[i] for i in sorted(labels)]
    test_report = classification_report(y_te, test_pred, labels=sorted(labels), target_names=names,
                                        digits=3, zero_division=0)
    val_report = classification_report(y_va, va_pred, labels=sorted(labels), target_names=names,
                                       digits=3, zero_division=0)
    cm = confusion_matrix(y_te, test_pred, labels=sorted(labels))

    fig, ax = plt.subplots(figsize=(max(6, n_cls * 1.1), max(5, n_cls)))
    ConfusionMatrixDisplay(cm, display_labels=names).plot(ax=ax, cmap="Blues", colorbar=False)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.set_title(f"Module 6 v{VERSION} millet disease, test set ({len(y_te)} images)\n"
                 f"{BACKBONE.split('.')[0]}, accuracy {test_metrics['accuracy']:.3f}, "
                 f"macro F1 {test_metrics['macro_f1']:.3f}")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    # index and per-image test predictions (the evaluator re-scores from these when the dataset is absent)
    df.drop(columns="_path").to_csv(INDEX_CSV, index=False)
    df.iloc[idx["test"]].drop(columns="_path").assign(
        pred_id=test_pred, confidence=test_proba.max(1).round(4)).to_csv(RES / "test_predictions.csv", index=False)

    # demo images: first test images per class that the exported model gets right
    for old in DEMO.glob("*"):
        old.unlink()
    for cid in sorted(labels):
        ok = [i for i, t, p in zip(idx["test"], y_te, test_pred) if t == cid and p == cid][:DEMO_PER_CLASS]
        for i in ok:
            r = df.iloc[i]
            shutil.copy2(r["_path"], DEMO / f"{r['class_dir']}__test__{r['image']}")

    split_counts = (df.groupby(["label_id", "split"]).size().unstack()
                    .reindex(columns=list(SPLITS)).fillna(0).astype(int))
    mean, std = model.mean_std
    n_params = sum(p.numel() for p in model.parameters())
    schema = {
        "module": MODULE_ID, "version": VERSION, "task": "multiclass_classification",
        "framework": "onnxruntime",
        "android": {
            "runtime": "onnxruntime-android",
            "note": "ONNX takes the image. Open as RGB, resize to 224x224 (bilinear, no crop), /255, CHW. "
                    "Normalisation is inside the graph.",
            "input_tensor": f"float32[1,3,{IMAGE_SIZE},{IMAGE_SIZE}] (name 'image', values 0-1)",
            "output_tensor": f"float32[1,{n_cls}] (name 'probabilities', label order below)",
            "model_file": MODEL_FILE,
            "model_size_mb": round(size_mb, 1),
        },
        "input_type": "image",
        "labels": [{"id": k, "name": n, "class_dir": f.lower(), "scientific": s} for k, (n, f, s) in classes.items()],
        "preprocessing": {
            "image": f"EXIF-rotate, RGB, resize {IMAGE_SIZE}x{IMAGE_SIZE} bilinear, /255, HWC->CHW",
            "bundled_in_onnx": [f"mean {mean} / std {std} normalisation",
                                f"{BACKBONE} (fine-tuned, all layers)", f"{n_cls}-class linear head", "softmax"],
        },
        "train": {
            "seed": SEED, "algorithm": f"ConvNeXt-V2 fine-tuned end to end (timm {BACKBONE})",
            "parameters": n_params,
            "dataset": str(DATA.name), "split": split_how,
            "epochs_max": EPOCHS, "epochs_run": len(history), "best_epoch": best_epoch, "batch": BATCH,
            "optimizer": f"AdamW, backbone lr {LR_BACKBONE}, head lr {LR_HEAD}, wd {WEIGHT_DECAY}",
            "schedule": f"{WARMUP} warm-up epochs, then cosine; early stop patience {PATIENCE}",
            "regularisation": f"drop path {DROP_PATH}, label smoothing 0.1, grad clip 1.0",
            "loss": "cross-entropy, balanced class weights",
            "augmentation": "train only: random resized crop (50-100%), h/v flip, rotate 90/180/270, colour jitter",
            "mixed_precision": device == "cuda",
            "class_counts": {labels[int(k)]: {s: int(v) for s, v in row.items()} for k, row in split_counts.iterrows()},
            "model_selection": "best epoch by val macro F1; test scored once with the exported ONNX",
        },
        "metrics_val": val_metrics,
        "metrics_test": test_metrics,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (ART / "schema.json").write_text(json.dumps(schema, indent=2))
    (ART / "labels.json").write_text(json.dumps(labels, indent=2))
    (ART / "manifest.json").write_text(json.dumps({
        "module": MODULE_ID, "version": VERSION,
        MODEL_FILE: sha256(onnx_path),
        "schema.json": sha256(ART / "schema.json"),
        "labels.json": sha256(ART / "labels.json"),
        "dataset": INDEX_CSV.relative_to(ROOT).as_posix(),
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
    print(json.dumps({"best_epoch": best_epoch, "val": val_metrics, "test": test_metrics,
                      "model_mb": round(size_mb, 1)}, indent=2))


if __name__ == "__main__":
    main()
