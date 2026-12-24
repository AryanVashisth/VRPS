"""Train the v2 pearl millet leaf-disease model (image CNN + "not millet" rejection).

Classes: Healthy, Rust, Blast, Downy mildew, Not millet.
Backbone: torchvision MobileNetV3-Large (ImageNet weights), fine-tuned.

Data (nothing is copied or modified; files are read in place):
  * Roboflow "pearl millet v1" export (CC BY 4.0): Healthy, Rust, Downy mildew
      ~/Downloads/VRPS 2/data/uploads/pearl millet.v1i.multiclass/{train,valid,test}/_classes.csv
  * Local field dataset: Rust, Blast (+ extra Healthy)
      ~/Documents/millet_disease_test/dataset/{Healthy,Rust,Blast}
  * PESGL (Zenodo 10.5281/zenodo.17086194, CC BY 4.0), a second, independent source (v2.1):
      data/external/pesgl/{healthy, sclerospora_graminicola, pyricularia}  (fetch: src/get_pesgl.py)
      healthy -> Healthy, Sclerospora graminicola -> Downy mildew (these are "green ear" photos of
      the infected ear, not leaves), Pyricularia sp. -> Blast. Exserohilum leaf spot is a disease
      the model has no class for: it is never trained, only reported.
      PESGL repeats shots of the same leaf/ear (and has exact copies), so near-duplicates are
      grouped by a perceptual hash and always land in the same split.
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
import io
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
PESGL = EXT / "pesgl"
PESGL_LABEL = {"healthy": "Healthy", "sclerospora_graminicola": "Downy mildew", "pyricularia": "Blast"}
PESGL_NO_CLASS = "exserohilum_rostratum"  # millet disease with no class in this model: report only
PESGL_DUP_BITS = 22  # dHash (12x12) Hamming distance at or below which two photos count as the same shot
VERSION = "2.1.0"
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
    return items + pesgl_items()


def _dhash(p: Path, n: int = 12) -> np.ndarray:
    a = np.asarray(Image.open(p).convert("L").resize((n + 1, n), Image.BILINEAR), dtype=np.int16)
    return (a[:, 1:] > a[:, :-1]).flatten()


def pesgl_groups(folder: Path) -> dict[Path, str]:
    """Group exact copies and near-identical shots (union-find on dHash distance)."""
    ps = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    hs = [_dhash(p) for p in ps]
    par = list(range(len(ps)))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            if int((hs[i] != hs[j]).sum()) <= PESGL_DUP_BITS:
                par[root(i)] = root(j)
    return {p: f"pesgl:{folder.name}:{ps[root(i)].stem}" for i, p in enumerate(ps)}


def pesgl_items() -> list[dict]:
    items = []
    for d, label in PESGL_LABEL.items():
        for p, g in pesgl_groups(PESGL / d).items():
            items.append({"path": str(p), "label": label, "group": g, "source": "pesgl"})
    return items


def pesgl_no_class_items() -> list[dict]:
    d = PESGL / PESGL_NO_CLASS
    return [{"path": str(p), "label": "Exserohilum leaf spot (no class)", "source": "pesgl"}
            for p in sorted(d.iterdir()) if p.suffix.lower() in (".jpg", ".jpeg", ".png")] if d.exists() else []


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


class Recompress:
    """Save the photo as a small JPEG and read it back: what another phone, WhatsApp or a web
    page does to a picture. Training on it is what lets the model read those photos later."""

    def __init__(self, p=0.5, quality=(30, 80), scale=(0.35, 1.0)):
        self.p, self.quality, self.scale = p, quality, scale

    def __call__(self, img):
        if random.random() > self.p:
            return img
        w, h = img.size
        f = random.uniform(*self.scale)
        small = img.resize((max(32, int(w * f)), max(32, int(h * f))), Image.BILINEAR)
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=random.randint(*self.quality))
        buf.seek(0)
        return Image.open(buf).convert("RGB").resize((w, h), Image.BICUBIC)


def tfs(robust: bool = False):
    """robust=True trains for photos from cameras the model has never seen.

    The v2.1 recipe below learned the three photo sets it was given so well that a leaf
    photographed on another phone, or copied off a web page, was read as the wrong disease or
    rejected as "not millet". The robust recipe keeps the same data and adds the differences
    between cameras: exposure and white balance, perspective and rotation, loss of sharpness,
    resolution and JPEG quality, and occasional grey. It costs accuracy on the training sources
    (they become harder) and buys accuracy on everything else.
    """
    if not robust:
        train = transforms.Compose([
            transforms.Resize(256), transforms.RandomResizedCrop(IMG, scale=(0.4, 1.0)),
            transforms.RandomHorizontalFlip(), transforms.RandomVerticalFlip(),
            transforms.ColorJitter(0.3, 0.3, 0.2, 0.03),
            transforms.RandomApply([transforms.GaussianBlur(5, (0.1, 2.0))], p=0.3),
            transforms.ToTensor(), transforms.Normalize(MEAN, STD)])
    else:
        train = transforms.Compose([
            transforms.Resize(256), transforms.RandomResizedCrop(IMG, scale=(0.3, 1.0), ratio=(0.7, 1.4)),
            transforms.RandomHorizontalFlip(), transforms.RandomVerticalFlip(),
            transforms.RandomApply([transforms.RandomRotation(25)], p=0.5),
            transforms.RandomApply([transforms.RandomPerspective(0.35, p=1.0)], p=0.3),
            transforms.ColorJitter(0.5, 0.5, 0.4, 0.08),
            transforms.RandomGrayscale(p=0.07),
            Recompress(p=0.5),
            transforms.RandomApply([transforms.GaussianBlur(5, (0.1, 2.5))], p=0.35),
            transforms.ToTensor(), transforms.Normalize(MEAN, STD),
            transforms.RandomErasing(p=0.25, scale=(0.02, 0.15))])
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
    ap.add_argument("--robust", action="store_true",
                    help="train for unseen cameras (see tfs): stronger colour, geometry and compression augmentation")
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
    tr_tf, te_tf = tfs(args.robust)

    # balanced sampling: each millet class and the negatives get the same share. Inside a millet
    # class, each photo source gets a share proportional to the square root of its size, so the
    # small PESGL set (a few dozen photos) is seen often enough to learn from without dominating.
    lab = [i["label"] for i in sp["train"]]
    cnt = Counter(lab)
    src_of = lambda it: it["source"].split(":")[0] if it["label"] != "Not millet" else "neg"
    cnt_src = Counter((i["label"], src_of(i)) for i in sp["train"])
    share = {}
    for l in cnt:
        tot = sum(np.sqrt(n) for (ll, _), n in cnt_src.items() if ll == l)
        for (ll, s), n in cnt_src.items():
            if ll == l:
                share[(l, s)] = np.sqrt(n) / tot
    w = [share[(i["label"], src_of(i))] / cnt_src[(i["label"], src_of(i))] for i in sp["train"]]
    print("sampling share per class and source:", {f"{l}|{s}": round(float(v), 3) for (l, s), v in sorted(share.items())})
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
    # v2.0 took the 1st percentile over all validation millet photos, which is set almost entirely
    # by the two big sources: real photos from a smaller source (PESGL) fell below it. Now the
    # 1st percentile is taken PER SOURCE and the lowest is used, so every source keeps >= 99%.
    vsrc = np.array([i["source"].split(":")[0] for i in sp["val"]])
    per_src = {s: float(np.percentile(vsim[(vY < NOT) & (vsrc == s)], 1))
               for s in sorted(set(vsrc[vY < NOT]))}
    gate = {"p_not_millet": 0.5, "min_similarity": min(per_src.values()), "min_confidence": 0.5,
            "min_similarity_rule": "lowest per-source 1st percentile of validation millet similarity",
            "min_similarity_per_source_p1": per_src}
    study = {}
    for thr in sorted({round(gate["min_similarity"], 3), 0.2, 0.25, 0.3, 0.35, 0.4, 0.45}):
        g = {**gate, "min_similarity": thr}
        pv, _, _ = decide(vL, vE, cents, g)
        mil = vY < NOT
        study[str(thr)] = {
            "val_millet_rejected": {s: f"{int(((pv == NOT) & mil & (vsrc == s)).sum())}/{int((mil & (vsrc == s)).sum())}"
                                    for s in per_src},
            "val_not_millet_rejected": f"{int((pv[~mil] == NOT).sum())}/{int((~mil).sum())}"}

    out_dir = ROOT / "results" / ("v2_1_eval" if args.mode == "eval" else "v2_1")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = evaluate(model, mk, sp, unseen, cents, gate, dev, out_dir)
    # PESGL photos of a disease the model has no class for (Exserohilum leaf spot) + the demo images
    extra = pesgl_no_class_items() + [{"path": str(p), "label": "demo", "source": "demo"}
                                      for p in sorted((ROOT / "data/demo_images").glob("*.jpg"))]
    if extra:
        eL, eE, _ = run(model, mk([{**i, "label": "Healthy"} for i in extra]), dev)  # label unused here
        ep, _, esim = decide(eL, eE, cents, gate)
        names = CLASSES + ["Uncertain"]
        report["extra_photos"] = [{"photo": Path(i["path"]).name, "what": i["label"], "model_says": names[x],
                                   "similarity": round(float(s), 3)} for i, x, s in zip(extra, ep, esim)]
    report["gate_threshold_study_val"] = study
    report.update({"version": VERSION, "mode": args.mode, "epochs": args.epochs, "best_val_macro_f1": best, "gate": gate,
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
        "version": VERSION, "classes": CLASSES, "millet_classes": MILLET, "input": [1, 3, IMG, IMG],
        "preprocess": {"resize": [IMG, IMG], "mean": MEAN, "std": STD, "channel_order": "RGB"}, "gate": gate,
        "backbone": "torchvision mobilenet_v3_large IMAGENET1K_V2, fine-tuned"}, indent=2))
    print("exported", art / "disease_v2.onnx")


if __name__ == "__main__":
    main()
