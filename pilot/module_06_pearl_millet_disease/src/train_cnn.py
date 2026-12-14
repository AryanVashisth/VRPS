"""Train the v2 pearl millet leaf-disease model (image CNN + "not millet" rejection).

Classes: Healthy, Rust, Blast, Downy mildew, Not millet.
Backbone: torchvision MobileNetV3-Large (ImageNet weights), fine-tuned.

Data (nothing is copied or modified; files are read in place):
  * Roboflow "pearl millet v1" export (CC BY 4.0): Healthy, Rust, Downy mildew
      ~/Downloads/VRPS 2/data/uploads/pearl millet.v1i.multiclass/{train,valid,test}/_classes.csv
  * Local field dataset: Rust, Blast (+ extra Healthy)
      ~/Documents/millet_disease_test/dataset/{Healthy,Rust,Blast}
  * Negatives ("Not millet"), downloaded into data/external/:
      Imagenette (10 everyday-object classes), CIFAR-10 (cars, trucks, planes, animals ...),
      PlantVillage leaves (tomato, maize, potato, apple, grape, soybean)

Splits are made by GROUP (all augmented copies of one photo stay together), 70/15/15.

    python src/train_cnn.py --mode eval    # holds out cars, trucks and tomato from training -> honest unseen-object test
    python src/train_cnn.py --mode final   # trains on every negative category, exports the ONNX used by the dashboard
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import pickle
import random
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import models, transforms

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
ROBOFLOW = HOME / "Downloads/VRPS 2/data/uploads/pearl millet.v1i.multiclass"
FIELD = HOME / "Documents/millet_disease_test/dataset"
EXT = ROOT / "data/external"
CLASSES = ["Healthy", "Rust", "Blast", "Downy mildew", "Not millet"]
MILLET = CLASSES[:4]
NOT = CLASSES.index("Not millet")
SEED = 42
IMG = 224
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
CIFAR_NAMES = ["airplane", "automobile", "bird", "cat", "deer", "dog", "frog", "horse", "ship", "truck"]
# Categories never used in training, to test rejection of objects the model has never seen.
# --mode eval  : cars, trucks and tomato held out (strictest test of the user's examples, model not exported)
# --mode final : church, parachute, golf ball, grape leaves held out; cars and tomato ARE trained (exported model)
UNSEEN = {
    "eval": {"cifar:automobile", "cifar:truck", "plantvillage:Tomato___healthy", "plantvillage:Tomato___Late_blight"},
    "final": {"imagenette:n03028079", "imagenette:n03888605", "imagenette:n03445777", "plantvillage:Grape___healthy"},
}


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def rf_group(name: str) -> str:
    return re.sub(r"_(jpg|jpeg|png)$", "", name.split(".rf.")[0], flags=re.I)


# ------------------------------------------------------------------ data index
def millet_items() -> list[dict]:
    items, rf_hashes = [], set()
    for split in ("train", "valid", "test"):
        base = ROBOFLOW / split
        rows = list(csv.reader(open(base / "_classes.csv")))
        hdr = [h.strip() for h in rows[0]]
        for r in rows[1:]:
            # Roboflow split the multi-word labels into word columns: "Rust disease" -> Rust+disease,
            # "Downy mildew disease" -> Downy+mildew+disease. 30 "Valid"-only rows have no usable label.
            on = frozenset(h for h, v in zip(hdr[1:], r[1:]) if v.strip() == "1")
            label = {frozenset({"Healthy"}): "Healthy", frozenset({"Rust", "disease"}): "Rust",
                     frozenset({"Downy", "mildew", "disease"}): "Downy mildew"}.get(on)
            p = base / r[0].strip()
            if label is None or not p.exists():
                continue
            rf_hashes.add(md5(p))
            items.append({"path": str(p), "label": label, "group": "rf:" + rf_group(p.name), "source": "roboflow"})
    for cls in ("Healthy", "Rust", "Blast"):
        for p in sorted((FIELD / cls).iterdir()):
            if p.suffix.lower() not in (".jpg", ".jpeg", ".png") or p.name.startswith("."):
                continue
            if cls == "Healthy" and md5(p) in rf_hashes:
                continue  # exact duplicate of a Roboflow image
            if cls in ("Rust", "Blast"):
                g = f"field:{cls}:" + re.sub(rf"^{cls}normal\d+", "", p.stem)
            else:
                g = "rf:" + rf_group(p.name) if ".rf." in p.name else "field:Healthy:" + p.stem
            items.append({"path": str(p), "label": cls, "group": g, "source": "field"})
    return items


def negative_items() -> list[dict]:
    items = []
    for split in ("train", "val"):
        for d in sorted((EXT / "imagenette2-160" / split).iterdir()):
            if d.is_dir():
                for p in sorted(d.glob("*.JPEG")):
                    items.append({"path": str(p), "label": "Not millet", "group": "inette:" + p.stem,
                                  "source": "imagenette:" + d.name})
    cifar_dir = EXT / "cifar-10-batches-py"
    out = EXT / "cifar_png"
    if not out.exists():
        out.mkdir()
        rng = np.random.default_rng(SEED)
        with open(cifar_dir / "test_batch", "rb") as f:
            b = pickle.load(f, encoding="bytes")
        data, labels = b[b"data"], b[b"labels"]
        for c in range(10):
            idx = [i for i, l in enumerate(labels) if l == c]
            for i in rng.choice(idx, 400, replace=False):
                arr = data[i].reshape(3, 32, 32).transpose(1, 2, 0)
                Image.fromarray(arr).save(out / f"{CIFAR_NAMES[c]}_{i}.png")
    for p in sorted(out.glob("*.png")):
        name = p.stem.split("_")[0]
        items.append({"path": str(p), "label": "Not millet", "group": "cifar:" + p.stem, "source": "cifar:" + name})
    for d in sorted((EXT / "plantvillage/raw/color").iterdir()):
        files = sorted(d.glob("*"))
        random.Random(SEED).shuffle(files)
        for p in files[:600]:
            items.append({"path": str(p), "label": "Not millet", "group": "pv:" + p.stem,
                          "source": "plantvillage:" + d.name})
    return items


def group_split(items, fr=(0.70, 0.15, 0.15)):
    by = defaultdict(list)
    for it in items:
        by[(it["label"], it["source"].split(":")[0], it["group"])].append(it)
    keys = sorted(by)
    random.Random(SEED).shuffle(keys)
    per = defaultdict(list)
    for k in keys:
        per[(k[0], k[1])].append(k)
    split = {"train": [], "val": [], "test": []}
    for ks in per.values():
        n = len(ks)
        a, b = int(n * fr[0]), int(n * (fr[0] + fr[1]))
        for name, part in (("train", ks[:a]), ("val", ks[a:b]), ("test", ks[b:])):
            for k in part:
                split[name] += by[k]
    return split


# ------------------------------------------------------------------ torch
class DS(Dataset):
    def __init__(self, items, tf):
        self.items, self.tf = items, tf

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        it = self.items[i]
        im = Image.open(it["path"]).convert("RGB")
        return self.tf(im), CLASSES.index(it["label"])


def tfs():
    train = transforms.Compose([
        transforms.Resize(256), transforms.RandomResizedCrop(IMG, scale=(0.4, 1.0)),
        transforms.RandomHorizontalFlip(), transforms.RandomVerticalFlip(),
        transforms.ColorJitter(0.3, 0.3, 0.2, 0.03),
        transforms.RandomApply([transforms.GaussianBlur(5, (0.1, 2.0))], p=0.3),
        transforms.ToTensor(), transforms.Normalize(MEAN, STD)])
    test = transforms.Compose([transforms.Resize((IMG, IMG)), transforms.ToTensor(), transforms.Normalize(MEAN, STD)])
    return train, test


class Net(nn.Module):
    """MobileNetV3-Large; returns (logits, L2-normalised 1280-d embedding)."""

    def __init__(self, pretrained=True):
        super().__init__()
        m = models.mobilenet_v3_large(weights=models.MobileNet_V3_Large_Weights.IMAGENET1K_V2 if pretrained else None)
        self.features, self.pool = m.features, m.avgpool
        self.embed = nn.Sequential(m.classifier[0], m.classifier[1])  # 960 -> 1280, hardswish
        self.drop = nn.Dropout(0.3)
        self.head = nn.Linear(1280, len(CLASSES))

    def forward(self, x):
        e = self.embed(torch.flatten(self.pool(self.features(x)), 1))
        return self.head(self.drop(e)), nn.functional.normalize(e, dim=1)


@torch.no_grad()
def run(model, loader, dev):
    model.eval()
    L, E, Y = [], [], []
    for x, y in loader:
        l, e = model(x.to(dev))
        L.append(l.float().cpu()); E.append(e.float().cpu()); Y.append(y)
    return torch.cat(L).numpy(), torch.cat(E).numpy(), torch.cat(Y).numpy()


def decide(logits, emb, centroids, gate):
    """Same rule as src/infer.py: 0-3 millet class, 4 = not millet, 5 = uncertain."""
    p = torch.softmax(torch.tensor(logits), 1).numpy()
    sim = (emb @ centroids.T).max(1)
    out = []
    for pi, s in zip(p, sim):
        if pi.argmax() == NOT or pi[NOT] >= gate["p_not_millet"] or s < gate["min_similarity"]:
            out.append(NOT)
        elif pi[:NOT].max() / pi[:NOT].sum() < gate["min_confidence"]:
            out.append(5)
        else:
            out.append(int(pi[:NOT].argmax()))
    return np.array(out), p, sim


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["eval", "final"], default="eval")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--neg-per-epoch", type=int, default=2000)
    args = ap.parse_args()
    torch.manual_seed(SEED); random.seed(SEED); np.random.seed(SEED)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")

    mil, neg = millet_items(), negative_items()
    held = UNSEEN[args.mode]
    unseen = [n for n in neg if n["source"] in held]
    neg_seen = [n for n in neg if n["source"] not in held]
    sp = group_split(mil + neg_seen)
    print("millet:", Counter(i["label"] for i in mil), "negatives:", len(neg_seen), "unseen:", len(unseen))
    for k, v in sp.items():
        print(k, Counter(i["label"] for i in v))
    tr_tf, te_tf = tfs()

    # balanced sampling: each millet class and the negatives get the same share
    lab = [i["label"] for i in sp["train"]]
    cnt = Counter(lab)
    w = [1.0 / cnt[l] for l in lab]
    n_per_epoch = 5 * min(args.neg_per_epoch, max(cnt.values()))
    sampler = WeightedRandomSampler(w, n_per_epoch, replacement=True, generator=torch.Generator().manual_seed(SEED))
    tl = DataLoader(DS(sp["train"], tr_tf), batch_size=48, sampler=sampler, num_workers=4, persistent_workers=True)
    mk = lambda its: DataLoader(DS(its, te_tf), batch_size=96, num_workers=4)

    model = Net().to(dev)
    opt = torch.optim.AdamW([{"params": model.features.parameters(), "lr": 3e-4},
                             {"params": list(model.embed.parameters()) + list(model.head.parameters()), "lr": 1e-3}],
                            weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[3e-4, 1e-3], total_steps=args.epochs * len(tl))
    crit = nn.CrossEntropyLoss(label_smoothing=0.05)
    vl = mk(sp["val"])
    best, best_state = -1, None
    for ep in range(args.epochs):
        model.train(); t0 = time.time(); tot = 0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            loss = crit(model(x)[0], y)
            opt.zero_grad(); loss.backward(); opt.step(); sched.step(); tot += loss.item()
        L, _, Y = run(model, vl, dev)
        from sklearn.metrics import f1_score
        f1 = f1_score(Y, L.argmax(1), average="macro")
        print(f"epoch {ep + 1}: loss {tot / len(tl):.3f}  val macro-F1 {f1:.4f}  ({time.time() - t0:.0f}s)", flush=True)
        if f1 > best:
            best, best_state = f1, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)

    # ---- calibrate the rejection gate on the validation split
    # class centres from up to 400 training images per millet class (a sample is enough for a mean)
    rng = random.Random(SEED)
    cent_items = []
    for c in MILLET:
        its = [i for i in sp["train"] if i["label"] == c]
        cent_items += rng.sample(its, min(400, len(its)))
    trL, trE, trY = run(model, mk(cent_items), dev)
    cents = np.stack([trE[trY == c].mean(0) for c in range(4)])
    cents /= np.linalg.norm(cents, axis=1, keepdims=True)
    vL, vE, vY = run(model, vl, dev)
    vsim = (vE @ cents.T).max(1)
    gate = {"p_not_millet": 0.5, "min_similarity": float(np.percentile(vsim[vY < NOT], 1)), "min_confidence": 0.5}

    out_dir = ROOT / "results" / ("v2_eval" if args.mode == "eval" else "v2")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = evaluate(model, mk, sp, unseen, cents, gate, dev, out_dir)
    report.update({"mode": args.mode, "epochs": args.epochs, "best_val_macro_f1": best, "gate": gate,
                   "split_counts": {k: dict(Counter(i["label"] for i in v)) for k, v in sp.items()},
                   "unseen_categories_held_out": sorted(held)})
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2))
    with open(out_dir / "test_split.csv", "w", newline="") as f:
        wr = csv.writer(f); wr.writerow(["path", "label", "source"])
        for it in sp["test"] + unseen:
            wr.writerow([it["path"], it["label"], it["source"]])
    if args.mode == "final":
        export(model, cents, gate, report)


def evaluate(model, mk, sp, unseen, cents, gate, dev, out_dir):
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
    L, E, Y = run(model, mk(sp["test"]), dev)
    pred, p, sim = decide(L, E, cents, gate)
    names = CLASSES + ["Uncertain"]
    mil = Y < NOT
    rep = {
        "test_raw_argmax": {"accuracy": accuracy_score(Y, L.argmax(1)), "macro_f1": f1_score(Y, L.argmax(1), average="macro"),
                            "report": classification_report(Y, L.argmax(1), labels=range(5), target_names=CLASSES, output_dict=True, zero_division=0),
                            "confusion": confusion_matrix(Y, L.argmax(1), labels=range(5)).tolist()},
        "test_with_gate": {"confusion_rows_true_cols_pred": confusion_matrix(Y, pred, labels=range(6)).tolist(), "labels": names,
                           "millet_images": int(mil.sum()),
                           "millet_correct": int((pred[mil] == Y[mil]).sum()),
                           "millet_rejected_as_not_millet": int((pred[mil] == NOT).sum()),
                           "millet_uncertain": int((pred[mil] == 5).sum()),
                           "not_millet_images": int((~mil).sum()),
                           "not_millet_rejected": int((pred[~mil] == NOT).sum())},
    }
    # per-source accuracy on the test split (shows if one source is easier)
    src = defaultdict(lambda: [0, 0])
    for it, pr, y in zip(sp["test"], pred, Y):
        k = f"{it['label']} | {it['source'].split(':')[0] if y < NOT else it['source']}"
        src[k][0] += int(pr == y); src[k][1] += 1
    rep["test_with_gate"]["per_source_correct"] = {k: f"{a}/{b}" for k, (a, b) in sorted(src.items())}
    if unseen:
        uL, uE, uY = run(model, mk(unseen), dev)
        up, _, _ = decide(uL, uE, cents, gate)
        by = defaultdict(lambda: [0, 0])
        for it, pr in zip(unseen, up):
            by[it["source"]][0] += int(pr == NOT); by[it["source"]][1] += 1
        rep["unseen_objects_rejected"] = {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())}
        rep["unseen_objects_wrongly_called_millet"] = dict(Counter(names[x] for x in up if x != NOT))
    (out_dir / "classification_report.txt").write_text(
        classification_report(Y, L.argmax(1), labels=range(5), target_names=CLASSES, digits=4, zero_division=0))
    print(json.dumps({k: v for k, v in rep.items() if k != "test_raw_argmax"}, indent=1))
    print(rep["test_raw_argmax"]["accuracy"], rep["test_raw_argmax"]["macro_f1"])
    return rep


def export(model, cents, gate, report):
    art = ROOT / "artifacts"
    model = model.cpu().eval()
    dummy = torch.randn(1, 3, IMG, IMG)
    torch.onnx.export(model, dummy, str(art / "disease_v2.onnx"), input_names=["image"], output_names=["logits", "embedding"],
                      dynamic_axes={"image": {0: "batch"}, "logits": {0: "batch"}, "embedding": {0: "batch"}},
                      opset_version=17, dynamo=False)
    np.save(art / "disease_v2_centroids.npy", cents.astype(np.float32))
    (art / "disease_v2.json").write_text(json.dumps({
        "version": "2.0.0", "classes": CLASSES, "millet_classes": MILLET, "input": [1, 3, IMG, IMG],
        "preprocess": {"resize": [IMG, IMG], "mean": MEAN, "std": STD, "channel_order": "RGB"}, "gate": gate,
        "backbone": "torchvision mobilenet_v3_large IMAGENET1K_V2, fine-tuned"}, indent=2))
    print("exported", art / "disease_v2.onnx")


if __name__ == "__main__":
    main()
