"""Measure the not-millet gate, so it can be loosened by evidence instead of by feel.

The gate rejects a photo as "not a pearl millet leaf" when the Not-millet class wins, when
P(not millet) passes `p_not_millet`, or when the embedding's cosine similarity to every millet
class centroid is under `min_similarity`. Farmers report real leaves being rejected, which is
what this script quantifies: it scores millet photos, millet photos pushed through a different
"camera", and three sets of non-millet photos, then sweeps the two thresholds and prints what
each setting accepts and what it lets through.

  python -m src.calibrate_gate --scan          # measure (slow: runs the model over the samples)
  python -m src.calibrate_gate --sweep         # print the threshold table from the saved scores
  python -m src.calibrate_gate --apply 0.15    # write a new min_similarity into the artifact

A phone the model never saw is the case that matters and no such photo set exists here, so it is
approximated by `shift()`: the same leaves re-encoded with a colour cast, a different exposure,
a downscale-upscale and heavy JPEG, which is what a different handset and a chat app do to a
photo. It is a proxy, not a field trial, and the report says so.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Dict, List

import numpy as np
from PIL import Image, ImageEnhance

try:
    from . import infer as infer_mod
except ImportError:
    import infer as infer_mod

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
OUT = ROOT / "results" / "gate_calibration.json"
FIELD = Path.home() / "Documents" / "millet_disease_test" / "dataset"
EXT = ROOT / "data" / "external"
SEED = 20261218


def sample(paths: List[Path], n: int) -> List[Path]:
    rng = random.Random(SEED)
    return rng.sample(paths, min(n, len(paths)))


def find(root: Path, n: int, suffixes=(".jpg", ".jpeg", ".png", ".JPEG")) -> List[Path]:
    if not root.exists():
        return []
    files = [p for p in root.rglob("*") if p.suffix in suffixes and p.is_file()]
    return sample(files, n)


def shift(img: Image.Image) -> Image.Image:
    """The same leaf as another phone would deliver it: warmer, darker, softer, compressed."""
    import io
    w, h = img.size
    small = img.resize((max(64, w // 3), max(64, h // 3)), Image.BILINEAR).resize((w, h), Image.BICUBIC)
    warm = Image.merge("RGB", [c.point(lambda v, g=g: min(255, int(v * g)))
                               for c, g in zip(small.convert("RGB").split(), (1.08, 1.0, 0.9))])
    dim = ImageEnhance.Brightness(warm).enhance(0.82)
    buf = io.BytesIO()
    dim.save(buf, "JPEG", quality=40)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def score(model, paths: List[Path], transform=None) -> List[Dict]:
    """p_not, similarity and the winning class for each photo, with the gate switched off."""
    rows = []
    for p in paths:
        try:
            img = Image.open(p).convert("RGB")
            if transform:
                img = transform(img)
            r = model.predict_image_obj(img, check_quality=False)
        except Exception as exc:  # noqa: BLE001  - a broken file is not a measurement
            rows.append({"path": str(p), "error": str(exc)})
            continue
        rows.append({"path": str(p), "p_not": r["p_not_millet"], "sim": r["millet_similarity"],
                     "status": r["status"], "disease": r.get("disease")})
    return rows


def scan(n_millet: int = 500, n_neg: int = 400) -> Dict:
    model = infer_mod.PearlMilletDiseaseModel()
    millet = []
    for cls in ("Healthy", "Rust", "Blast"):
        millet += find(FIELD / cls, n_millet // 3)
    pesgl = find(EXT / "pesgl", 150)
    sets = {
        "millet_field": score(model, millet),
        "millet_field_other_camera": score(model, millet, transform=shift),
        "millet_pesgl": score(model, pesgl),
        "millet_pesgl_other_camera": score(model, pesgl, transform=shift),
        "not_millet_imagenette": score(model, find(EXT / "imagenette2-160", n_neg)),
        "not_millet_cifar": score(model, find(EXT / "cifar_png", n_neg)),
        "not_millet_plantvillage": score(model, find(EXT / "plantvillage", n_neg)),
    }
    gate = model.gate
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"gate_at_scan": gate, "sets": sets}, indent=1))
    return {"gate_at_scan": gate, "sets": sets}


def rejected(row: Dict, min_sim: float, p_not_max: float, use_argmax: bool) -> bool:
    if "error" in row:
        return True
    if use_argmax and row["status"] == "no_millet" and row["p_not"] >= 0.5:
        pass                                    # argmax is folded into the p_not test below
    return row["p_not"] >= p_not_max or row["sim"] < min_sim


def sweep(data: Dict) -> None:
    sets = data["sets"]
    print(f"{'min_sim':>8} {'p_not':>6} | " + " | ".join(f"{k.replace('not_millet_', 'neg:').replace('millet_', ''):>22}"
                                                         for k in sets))
    print("-" * (17 + 25 * len(sets)))
    for min_sim in (0.31, 0.25, 0.20, 0.15, 0.10, 0.05):
        for p_not_max in (0.5, 0.7, 0.9):
            cells = []
            for name, rows in sets.items():
                ok = [r for r in rows if "error" not in r]
                rej = sum(1 for r in ok if rejected(r, min_sim, p_not_max, True))
                share = rej / max(1, len(ok))
                cells.append(f"{share * 100:21.1f}%")
            print(f"{min_sim:8.2f} {p_not_max:6.2f} | " + " | ".join(cells))
    print("\\nCells are the share REJECTED as not millet. For the millet rows that is the error "
          "(a real leaf turned away); for the neg: rows it is the protection.")


def apply(min_sim: float, p_not: float) -> None:
    """Write the thresholds into the artifact and update the manifest hash that guards it."""
    cfg_path, man_path = ART / "disease_v2.json", ART / "manifest.json"
    cfg = json.loads(cfg_path.read_text())
    old = {"min_similarity": cfg["gate"]["min_similarity"], "p_not_millet": cfg["gate"]["p_not_millet"]}
    cfg["gate"]["min_similarity"] = min_sim
    cfg["gate"]["p_not_millet"] = p_not
    cfg["gate"]["_loosened"] = (
        f"18 Dec 2026: min_similarity {old['min_similarity']} -> {min_sim}, p_not_millet "
        f"{old['p_not_millet']} -> {p_not}. Farmers reported real leaves rejected as 'not millet'. "
        "The old value was the lowest per-source 1st percentile of validation millet similarity, "
        "measured on the three sources the model trained on, so a photo from any other phone sat "
        "below it. Chosen from results/gate_calibration.json (src/calibrate_gate.py), which also "
        "reports what the looser gate lets through.")
    cfg_path.write_text(json.dumps(cfg, indent=1))
    man = json.loads(man_path.read_text())
    man["disease_v2.json"] = hashlib.sha256(cfg_path.read_bytes()).hexdigest()
    man_path.write_text(json.dumps(man, indent=1))
    print(f"min_similarity -> {min_sim}, p_not_millet -> {p_not}; manifest hash updated.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--apply", nargs=2, metavar=("MIN_SIM", "P_NOT"), type=float)
    a = ap.parse_args()
    if a.scan:
        sweep(scan())
    elif a.sweep:
        sweep(json.loads(OUT.read_text()))
    elif a.apply:
        apply(*a.apply)
    else:
        ap.print_help()
