"""Rebuild Module 6 pilot v4: CNN embeddings + logistic head, one ONNX file.

Classes (8): Blast, Downy mildew, Healthy, Mottle streak, Rust, Seedling blight,
Smut, Wilt.

Data: Millet Disease Image Dataset v2 (MILLET_V2, default
~/Downloads/millet_disease_dataset_v2/millet_disease_dataset_v2). It holds
7,484 finger millet (ragi) and pearl millet images in train/ val/ test/
<Class>/ folders. Its split is already leak-free: rotated, flipped or
near-identical copies of one leaf sit in one split only.

Method: a pretrained EfficientNet-B0 (ImageNet, frozen) embeds each image and a
logistic-regression head is trained on the embeddings. Train images also get 3
fixed variants (mirror, rotate 90, centre crop), and classes are weighted
"balanced". C is chosen on val. The exported head is refit on train+val and
scored once on test. Backbone and head are exported together, so the ONNX
input is the image itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
import pandas as pd
import torch
import torchvision
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.preprocessing import StandardScaler

from .features import IMAGE_SIZE, augmentations, image_array, load_rgb

ROOT = Path(__file__).resolve().parents[1]
PROC, ART, RES, DEMO = (ROOT / "data/processed", ROOT / "artifacts", ROOT / "results", ROOT / "data/demo_images")
CACHE = ROOT / "data" / "cache"
DATA = Path(os.environ.get("MILLET_V2")
            or Path.home() / "Downloads" / "millet_disease_dataset_v2" / "millet_disease_dataset_v2")
INDEX_CSV = PROC / "millet_images_v4.csv"
EMB_CACHE = CACHE / "embeddings_v4.npz"
MODULE_ID = "module_06_pearl_millet_disease"
VERSION = "4.0.0"
MODEL_FILE = "disease_v4.onnx"
OLD_MODELS = ("disease_v1.onnx", "disease_v2.onnx", "disease_v3.onnx")
SEED = 42
SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = ("train", "val", "test")
DEMO_PER_CLASS = 2
C_GRID = [0.01, 0.03, 0.1, 0.3, 1.0]
TRAIN_AUG = (0, 2, 5)  # indices into features.augmentations(): mirror, rotate 90, centre crop
MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]

# label id -> (display name, dataset folder, causal agent)
CLASSES = {
    0: ("Blast", "Blast", "Magnaporthe grisea (Pyricularia)"),
    1: ("Downy mildew", "Downy_Mildew", "Sclerospora graminicola"),
    2: ("Healthy", "Healthy", "none"),
    3: ("Mottle streak", "Mottle_Streak", "virus (finger millet mottle streak)"),
    4: ("Rust", "Rust", "Puccinia substriata (pearl millet) / Uromyces eragrostidis (finger millet)"),
    5: ("Seedling blight", "Seedling_Blight", "not given by the source"),
    6: ("Smut", "Smut", "Moesziomyces penicillariae (pearl millet)"),
    7: ("Wilt", "Wilt", "not given by the source"),
}
LABELS = {k: v[0] for k, v in CLASSES.items()}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Embedder(torch.nn.Module):
    """ImageNet-normalise + EfficientNet-B0 trunk -> 1280-d embedding."""

    def __init__(self) -> None:
        super().__init__()
        net = torchvision.models.efficientnet_b0(weights=torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1)
        self.features, self.pool = net.features, net.avgpool
        self.register_buffer("mean", torch.tensor(MEAN).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor(STD).view(1, 3, 1, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = (x - self.mean) / self.std
        return torch.flatten(self.pool(self.features(x)), 1)


class Classifier(torch.nn.Module):
    def __init__(self, embedder: Embedder, weight: np.ndarray, bias: np.ndarray) -> None:
        super().__init__()
        self.embedder = embedder
        self.head = torch.nn.Linear(weight.shape[1], weight.shape[0])
        with torch.no_grad():
            self.head.weight.copy_(torch.from_numpy(weight.astype(np.float32)))
            self.head.bias.copy_(torch.from_numpy(bias.astype(np.float32)))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.head(self.embedder(x)), dim=1)


def collect_images() -> pd.DataFrame:
    if not DATA.is_dir():
        raise SystemExit(f"Dataset not found: {DATA}. Set MILLET_V2 to the folder that holds train/ val/ test/.")
    rows = []
    for split in SPLITS:
        for cid, (_, folder, _) in CLASSES.items():
            files = sorted(p for p in (DATA / split / folder).glob("*")
                           if p.is_file() and p.suffix.lower() in SUFFIXES)
            if not files:
                raise SystemExit(f"No images in {DATA / split / folder}")
            augs = TRAIN_AUG if split == "train" else ()
            for p in files:
                for k in (-1, *augs):
                    rows.append({"split": split, "image": p.name, "class_dir": folder.lower(),
                                 "label_id": cid, "aug": k + 1, "_path": str(p)})
    df = pd.DataFrame(rows)
    counts = df[df["aug"] == 0].pivot_table(index="class_dir", columns="split", values="image",
                                            aggfunc="count")[list(SPLITS)]
    print(counts.to_string())
    return df


@torch.no_grad()
def embed(df: pd.DataFrame, embedder: Embedder) -> np.ndarray:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"  device: {torch.cuda.get_device_name(0) if device == 'cuda' else 'cpu'}", flush=True)
    embedder.eval().to(device)
    out, batch = [], []
    t0 = time.time()

    def flush() -> None:
        if batch:
            out.append(embedder(torch.from_numpy(np.stack(batch)).to(device)).cpu().numpy())
            batch.clear()

    cur_path, variants = None, None
    for i, (path, k) in enumerate(zip(df["_path"], df["aug"])):
        if path != cur_path:
            cur_path, img = path, load_rgb(path)
            variants = [img] + augmentations(img)  # aug k -> variants[k] (k-1 into augmentations)
        batch.append(image_array(variants[k]))
        if len(batch) == 64:
            flush()
        if i and i % 2000 == 0:
            rate = i / (time.time() - t0)
            print(f"  embedded {i}/{len(df)}  ({rate:.0f} img/s, ~{(len(df) - i) / rate / 60:.1f} min left)", flush=True)
    flush()
    embedder.cpu()  # ONNX export and parity check run on CPU
    return np.concatenate(out).astype(np.float32)


def fit_head(X: np.ndarray, y: np.ndarray, C: float):
    scaler = StandardScaler().fit(X)
    clf = LogisticRegression(C=C, class_weight="balanced", max_iter=5000, random_state=SEED)
    clf.fit(scaler.transform(X), y)
    return scaler, clf


def predict_proba(head, X: np.ndarray) -> np.ndarray:
    scaler, clf = head
    return clf.predict_proba(scaler.transform(X))


def scores(y, pred) -> dict:
    p, r, f1, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
    return {"accuracy": round(float(accuracy_score(y, pred)), 4), "macro_precision": round(float(p), 4),
            "macro_recall": round(float(r), 4), "macro_f1": round(float(f1), 4)}


def main() -> None:
    for d in (ART, RES, PROC, CACHE, DEMO):
        d.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(SEED)
    df = collect_images()
    embedder = Embedder()

    key = hashlib.sha256("|".join(f"{p}:{a}" for p, a in zip(df["_path"], df["aug"])).encode()).hexdigest()
    if EMB_CACHE.exists() and np.load(EMB_CACHE)["key"].item() == key:
        print("Using cached embeddings")
        X = np.load(EMB_CACHE)["X"]
    else:
        print(f"Embedding {len(df)} images with EfficientNet-B0 (CPU)...")
        X = embed(df, embedder)
        np.savez_compressed(EMB_CACHE, X=X.astype(np.float16), key=np.array(key))
        X = X.astype(np.float16)  # match what the cache returns next time
    X = X.astype(np.float32)
    y = df["label_id"].to_numpy()
    split = df["split"].to_numpy()
    orig = (df["aug"] == 0).to_numpy()
    tr = np.where(split == "train")[0]
    va = np.where((split == "val") & orig)[0]
    te = np.where((split == "test") & orig)[0]
    trva = np.where(split != "test")[0]

    # choose C on val (head trained on train only)
    best = None
    for C in C_GRID:
        f1 = f1_score(y[va], predict_proba(fit_head(X[tr], y[tr], C), X[va]).argmax(1), average="macro")
        print(f"C={C}: val macro F1 {f1:.4f}")
        if best is None or f1 > best[1]:
            best = (C, float(f1))
    C = best[0]
    val_pred = predict_proba(fit_head(X[tr], y[tr], C), X[va]).argmax(1)
    val_metrics = scores(y[va], val_pred)

    # final head on train+val, scored once on test; the scaler is folded into the linear layer
    scaler, clf = fit_head(X[trva], y[trva], C)
    test_proba = predict_proba((scaler, clf), X[te])
    test_pred = test_proba.argmax(1)
    test_metrics = scores(y[te], test_pred)
    names = [LABELS[i] for i in sorted(LABELS)]
    test_report = classification_report(y[te], test_pred, labels=sorted(LABELS), target_names=names,
                                        digits=3, zero_division=0)
    val_report = classification_report(y[va], val_pred, labels=sorted(LABELS), target_names=names,
                                       digits=3, zero_division=0)
    cm = confusion_matrix(y[te], test_pred, labels=sorted(LABELS))

    fig, ax = plt.subplots(figsize=(9, 8))
    ConfusionMatrixDisplay(cm, display_labels=names).plot(ax=ax, cmap="Blues", colorbar=False)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    ax.set_title(f"Module 6 v4 millet disease, test set ({len(te)} images)\n"
                 f"EfficientNet-B0 + logistic head, accuracy {test_metrics['accuracy']:.3f}, "
                 f"macro F1 {test_metrics['macro_f1']:.3f}")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    W = clf.coef_ / scaler.scale_
    b = clf.intercept_ - W @ scaler.mean_
    model = Classifier(embedder, W, b).eval()
    onnx_path = ART / MODEL_FILE
    torch.onnx.export(model, torch.zeros(1, 3, IMAGE_SIZE, IMAGE_SIZE), str(onnx_path),
                      input_names=["image"], output_names=["probabilities"],
                      dynamic_axes={"image": {0: "n"}, "probabilities": {0: "n"}},
                      opset_version=17, dynamo=False)
    for old in OLD_MODELS:
        (ART / old).unlink(missing_ok=True)

    # ONNX (image in) vs sklearn (cached embedding in) on 200 test images
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    check = te[:: max(1, len(te) // 200)][:200]
    imgs = np.stack([image_array(df["_path"].iloc[i]) for i in check])
    onnx_pred = sess.run(None, {"image": imgs})[0].argmax(1)
    agree = float(np.mean(onnx_pred == clf.predict(scaler.transform(X[check]))))
    test_metrics["onnx_sklearn_agreement"] = round(agree, 4)

    df.drop(columns="_path").to_csv(INDEX_CSV, index=False)

    # demo images: first test images per class that the exported model gets right
    for old in DEMO.glob("*"):
        old.unlink()
    for cid in sorted(LABELS):
        rows = [i for i, t, p in zip(te, y[te], test_pred) if t == cid and p == cid][:DEMO_PER_CLASS]
        for i in rows:
            r = df.iloc[i]
            shutil.copy2(r["_path"], DEMO / f"{r['class_dir']}__test__{r['image']}")

    counts = df[orig].groupby(["label_id", "split"]).size().unstack()[list(SPLITS)]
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
            "bundled_in_onnx": ["ImageNet mean/std normalisation", "EfficientNet-B0 trunk (frozen, ImageNet)",
                                "standard scaler (folded into linear head)", "logistic regression head", "softmax"],
        },
        "train": {
            "seed": SEED, "algorithm": "EfficientNet-B0 embeddings + LogisticRegression",
            "dataset": "Millet Disease Image Dataset v2 (finger millet / ragi + pearl millet, 7,484 images)",
            "logreg_C": C, "c_chosen_on": "val macro F1", "class_weight": "balanced",
            "class_counts": {LABELS[int(k)]: {s: int(v) for s, v in row.items()} for k, row in counts.iterrows()},
            "augmentation": "train only: original + mirror, rotate 90, centre crop (84%)",
            "split": "dataset's own leak-free train/val/test split (grouped by leaf)",
            "exported_model": "head refit on train+val, scored once on test",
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
        "dataset": INDEX_CSV.relative_to(ROOT).as_posix(),
        "dataset_rows": int(orig.sum()),
    }, indent=2))
    (RES / "metrics.json").write_text(json.dumps(
        {"test": test_metrics, "val": val_metrics, "logreg_C": C,
         "test_classification_report": test_report, "val_classification_report": val_report,
         "test_confusion_matrix": {"labels": names, "rows_true_cols_pred": cm.tolist()}}, indent=2))
    (RES / "classification_report.txt").write_text(
        f"Test set (head trained on train+val, C={C})\n" + test_report
        + "\nVal set (head trained on train only)\n" + val_report)
    print("Val\n" + val_report)
    print("Test\n" + test_report)
    print(json.dumps({"val": val_metrics, "test": test_metrics}, indent=2))


if __name__ == "__main__":
    main()
