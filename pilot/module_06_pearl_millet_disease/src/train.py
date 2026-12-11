"""Rebuild Module 6 pilot v3: CNN embeddings + logistic head, one ONNX file.

Classes: Blast, Downy mildew, Healthy, Rust.

Why v3: the v2 colour-histogram model could not separate Downy mildew from
Healthy reliably. Its yellow streaks and white growth look like a healthy leaf
in a colour summary. v3 uses a pretrained EfficientNet-B0 (ImageNet) to embed
each image and trains a logistic-regression head on the embeddings. Backbone
and head are exported together, so the ONNX input is the image itself.

Data
* New dataset (MILLET_IMAGES, default ~/Downloads/archive (13)/dataset):
  blast/, Healthy/, rust/.
* PESGL Zenodo images (PESGL_IMAGES, default
  <repo>/module_03_pearl_millet_disease/data/images, fetched by its
  download_data.py): sclerospora_graminicola/ -> Downy mildew, healthy/ -> Healthy.
  PESGL healthy leaves are added on purpose: Downy mildew comes only from
  PESGL, so the model has to tell the two apart within one photo source.
  The small PESGL sets get 8 fixed augmentations each (training only).

Split: augmented copies of one photo share a group (StratifiedGroupKFold(5)).
Metrics count original images only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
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
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

from .features import IMAGE_SIZE, augmentations, image_array, load_rgb

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parents[1]
PROC, ART, RES, DEMO = (ROOT / "data/processed", ROOT / "artifacts", ROOT / "results", ROOT / "data/demo_images")
CACHE = ROOT / "data" / "cache"
NEW_IMAGES = Path(os.environ.get("MILLET_IMAGES") or Path.home() / "Downloads" / "archive (13)" / "dataset")
PESGL_IMAGES = Path(os.environ.get("PESGL_IMAGES") or REPO_ROOT / "module_03_pearl_millet_disease" / "data" / "images")
INDEX_CSV = PROC / "pearl_millet_images_v3.csv"
EMB_CACHE = CACHE / "embeddings_v3.npz"
MODULE_ID = "module_06_pearl_millet_disease"
VERSION = "3.0.0"
MODEL_FILE = "disease_v3.onnx"
SEED = 42
SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DEMO_PER_CLASS = 2
C_GRID = [0.05, 0.1, 0.3, 1.0]
MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]

LABELS = {0: "Blast", 1: "Downy mildew", 2: "Healthy", 3: "Rust"}
CLASS_DIRS = {0: "blast", 1: "sclerospora_graminicola", 2: "healthy", 3: "rust"}
CLASS_SCIENTIFIC = {0: "Pyricularia / Magnaporthe grisea", 1: "Sclerospora graminicola",
                    2: "none", 3: "Puccinia substriata var. penicillariae"}
# (label id, root, sub-folder, source tag, n augmentations)
SOURCES = [
    (0, NEW_IMAGES, "blast", "new", 0),
    (2, NEW_IMAGES, "Healthy", "new", 0),
    (3, NEW_IMAGES, "rust", "new", 0),
    (1, PESGL_IMAGES, "sclerospora_graminicola", "pesgl", 8),
    (2, PESGL_IMAGES, "healthy", "pesgl", 8),
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def photo_group(source: str, cname: str, filename: str) -> str:
    """Same id for all augmented copies of one original photo."""
    stem = Path(filename).stem
    stem = re.sub(r"_jpg\.rf\.[0-9a-f]+$", "", stem)        # Roboflow copies
    stem = re.sub(r"^(Blast|Rust)normal\d+", "", stem)     # Blastnormal0DSC_0002 -> DSC_0002
    return f"{source}/{cname}/{stem}"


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
    rows = []
    for cid, root, folder, source, n_aug in SOURCES:
        files = sorted(p for p in (root / folder).rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES)
        if not files:
            raise SystemExit(f"No images in {root / folder}. Set MILLET_IMAGES / PESGL_IMAGES "
                             "(PESGL: run module_03_pearl_millet_disease/download_data.py).")
        print(f"{LABELS[cid]:13s} {source:5s} {len(files):5d} images  (+{n_aug} aug each)")
        for p in files:
            for k in range(n_aug + 1):
                rows.append({"image": p.name, "class_dir": CLASS_DIRS[cid], "label_id": cid,
                             "source": source, "aug": k, "group": photo_group(source, CLASS_DIRS[cid], p.name),
                             "_path": str(p)})
    return pd.DataFrame(rows)


@torch.no_grad()
def embed(df: pd.DataFrame, embedder: Embedder) -> np.ndarray:
    embedder.eval()
    out, batch = [], []

    def flush() -> None:
        if batch:
            out.append(embedder(torch.from_numpy(np.stack(batch))).numpy())
            batch.clear()

    has_aug = set(df.loc[df["aug"] > 0, "_path"])
    cur_path, variants = None, None
    for i, (path, k) in enumerate(zip(df["_path"], df["aug"])):
        if path != cur_path:
            cur_path, img = path, load_rgb(path)
            variants = [img] + (augmentations(img) if path in has_aug else [])
        batch.append(image_array(variants[k]))
        if len(batch) == 64:
            flush()
        if i and i % 1000 == 0:
            print(f"  embedded {i}/{len(df)}")
    flush()
    return np.concatenate(out).astype(np.float32)


def fit_head(X: np.ndarray, y: np.ndarray, C: float):
    scaler = StandardScaler().fit(X)
    clf = LogisticRegression(C=C, class_weight="balanced", max_iter=3000, random_state=SEED)
    clf.fit(scaler.transform(X), y)
    return scaler, clf


def predict_proba(head, X: np.ndarray) -> np.ndarray:
    scaler, clf = head
    return clf.predict_proba(scaler.transform(X))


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
        print(f"Embedding {len(df)} images with EfficientNet-B0 (CPU, a few minutes)...")
        X = embed(df, embedder)
        np.savez_compressed(EMB_CACHE, X=X.astype(np.float16), key=np.array(key))
        X = X.astype(np.float16)  # match what the cache returns next time
    X = X.astype(np.float32)
    y = df["label_id"].to_numpy()
    groups = df["group"].to_numpy()
    orig = (df["aug"] == 0).to_numpy()

    # folds on original photos, then expand to their augmented copies
    o = df[orig].reset_index()
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    folds = []
    for tr, te in sgkf.split(o, o["label_id"], o["group"]):
        te_groups = set(o.loc[te, "group"])
        is_te = df["group"].isin(te_groups).to_numpy()
        folds.append((np.where(~is_te)[0], np.where(is_te & orig)[0]))

    # pick C by group-CV macro F1, keep out-of-fold probabilities
    best = None
    for C in C_GRID:
        oof = np.zeros((len(df), len(LABELS)), dtype=np.float32)
        f1s = []
        for tr, te in folds:
            oof[te] = predict_proba(fit_head(X[tr], y[tr], C), X[te])
            f1s.append(f1_score(y[te], oof[te].argmax(1), average="macro"))
        print(f"C={C}: CV macro F1 {np.mean(f1s):.4f} +/- {np.std(f1s):.4f}")
        if best is None or np.mean(f1s) > best[1]:
            best = (C, float(np.mean(f1s)), float(np.std(f1s)), oof.copy())
    C, cv_mean, cv_std, oof = best

    tr, te = folds[0]
    head = fit_head(X[tr], y[tr], C)
    pred = predict_proba(head, X[te]).argmax(1)
    acc = accuracy_score(y[te], pred)
    p, r, f1, _ = precision_recall_fscore_support(y[te], pred, average="macro", zero_division=0)
    names = [LABELS[i] for i in sorted(LABELS)]
    report = classification_report(y[te], pred, labels=sorted(LABELS), target_names=names, digits=3, zero_division=0)

    # out-of-fold view of every original photo (all 5 folds)
    oof_idx = np.where(orig)[0]
    oof_pred = oof[oof_idx].argmax(1)
    oof_report = classification_report(y[oof_idx], oof_pred, labels=sorted(LABELS), target_names=names,
                                       digits=3, zero_division=0)
    pesgl = oof_idx[df["source"].to_numpy()[oof_idx] == "pesgl"]
    pesgl_cm = confusion_matrix(y[pesgl], oof[pesgl].argmax(1), labels=[1, 2]).tolist()

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    ConfusionMatrixDisplay(confusion_matrix(y[te], pred, labels=sorted(LABELS)),
                           display_labels=names).plot(ax=axes[0], cmap="Blues", colorbar=False)
    axes[0].set_title("Holdout (fold 0)")
    ConfusionMatrixDisplay(confusion_matrix(y[oof_idx], oof_pred, labels=sorted(LABELS)),
                           display_labels=names).plot(ax=axes[1], cmap="Blues", colorbar=False)
    axes[1].set_title("Out-of-fold, all 5 folds")
    for ax in axes:
        plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    fig.suptitle("Pilot Module 6 v3 pearl millet (EfficientNet-B0 + logistic head, photo-group split)")
    fig.tight_layout()
    fig.savefig(RES / "confusion_matrix.png", dpi=140)
    plt.close(fig)

    # final head on all rows; fold the scaler into the linear layer and export
    scaler, clf = fit_head(X, y, C)
    W = clf.coef_ / scaler.scale_
    b = clf.intercept_ - W @ scaler.mean_
    model = Classifier(embedder, W, b).eval()
    onnx_path = ART / MODEL_FILE
    torch.onnx.export(model, torch.zeros(1, 3, IMAGE_SIZE, IMAGE_SIZE), str(onnx_path),
                      input_names=["image"], output_names=["probabilities"],
                      dynamic_axes={"image": {0: "n"}, "probabilities": {0: "n"}},
                      opset_version=17, dynamo=False)
    for old in ("disease_v1.onnx", "disease_v2.onnx"):
        (ART / old).unlink(missing_ok=True)

    # ONNX vs sklearn on 200 holdout originals (full image path through ONNX)
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    check = te[:: max(1, len(te) // 200)][:200]
    imgs = np.stack([image_array(df["_path"].iloc[i]) for i in check])
    onnx_pred = sess.run(None, {"image": imgs})[0].argmax(1)
    agree = float(np.mean(onnx_pred == clf.predict(scaler.transform(X[check]))))

    metrics = {
        "accuracy": round(float(acc), 4), "macro_precision": round(float(p), 4),
        "macro_recall": round(float(r), 4), "macro_f1": round(float(f1), 4),
        "cv5_macro_f1_mean": round(cv_mean, 4), "cv5_macro_f1_std": round(cv_std, 4),
        "onnx_sklearn_agreement": round(agree, 6),
    }
    df.drop(columns="_path").to_csv(INDEX_CSV, index=False)

    # demo images: first N distinct photos per class and source
    for old in DEMO.glob("*"):
        old.unlink()
    for (cid, src), g in df[orig].groupby(["label_id", "source"]):
        for _, row in g.drop_duplicates("group").head(DEMO_PER_CLASS).iterrows():
            shutil.copy2(row["_path"], DEMO / f"{row['class_dir']}__{src}__{row['image']}")

    counts = df[orig].groupby(["label_id", "source"]).size()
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
        "labels": [{"id": k, "name": v, "class_dir": CLASS_DIRS[k], "scientific": CLASS_SCIENTIFIC[k]}
                   for k, v in LABELS.items()],
        "preprocessing": {
            "image": f"EXIF-rotate, RGB, resize {IMAGE_SIZE}x{IMAGE_SIZE} bilinear, /255, HWC->CHW",
            "bundled_in_onnx": ["ImageNet mean/std normalisation", "EfficientNet-B0 trunk (frozen, ImageNet)",
                                "standard scaler (folded into linear head)", "logistic regression head", "softmax"],
        },
        "train": {
            "seed": SEED, "algorithm": "EfficientNet-B0 embeddings + LogisticRegression",
            "logreg_C": C, "class_weight": "balanced",
            "n_original_images": int(orig.sum()), "n_rows_with_aug": int(len(df)),
            "n_photo_groups": int(df["group"].nunique()),
            "class_counts": {f"{LABELS[int(k)]} ({s})": int(v) for (k, s), v in counts.items()},
            "augmentation": "8 fixed variants (flips, rotations, crop, autocontrast) for PESGL images only",
            "split": "StratifiedGroupKFold(5) on original photos, fold 0 = holdout; metrics on originals only",
            "exported_model": "head refit on all rows",
            "pesgl_oof_confusion_downy_vs_healthy": {"rows_true": ["Downy mildew", "Healthy"],
                                                     "cols_pred": ["Downy mildew", "Healthy"],
                                                     "matrix": pesgl_cm},
            "dropped_from_v1": ["Exserohilum leaf spot"],
            "missing_classes": ["pearl millet smut", "ergot"],
        },
        "metrics_holdout": metrics,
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
        {"holdout": metrics, "classification_report": report, "out_of_fold_report": oof_report,
         "pesgl_oof_confusion_downy_vs_healthy": pesgl_cm}, indent=2))
    (RES / "classification_report.txt").write_text(
        "Holdout (fold 0)\n" + report + "\nOut-of-fold, all original photos\n" + oof_report)
    print("Holdout\n" + report)
    print("Out-of-fold\n" + oof_report)
    print("PESGL Downy vs Healthy (rows true DM/H, cols pred DM/H):", pesgl_cm)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
