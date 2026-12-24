"""Is the model reading the leaf, or the background? Measured, not eyeballed.

    python3 src/heatmap_study.py            # numbers + a figure of examples
    python3 src/heatmap_study.py --n 400    # more photos

This module's photo sources look very different from one another (Roboflow crops,
field photos, PESGL whole ears on a plain backdrop), which is exactly the setting in
which a model can get the right answer by learning the backdrop instead of the
disease. The Grad-CAM gives a way to check.

For each test photo it computes the heatmap and two numbers:

  border_share   how much of the heat sits in the outer ring (the outer eighth on
                 each side, 44% of the area). A model spread evenly over the photo
                 scores about 0.44; a model reading only the middle scores near 0.
  top10pct_share how much of the heat is in the hottest 10% of the image: high means
                 the model is pointing at a small patch (a lesion), low means it is
                 looking everywhere.

Reported per class and per source, and split by whether the prediction was right.
A source whose border_share is much higher than the rest is the warning sign.

The comparison that matters is against a photo with no leaf at all: the "Not millet"
photos give the border_share of a model that has nothing to lock on to.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import heatmap as hm  # noqa: E402
from infer import PearlMilletDiseaseModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "heatmaps"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300, help="millet photos to measure")
    ap.add_argument("--n-neg", type=int, default=100, help="not-millet photos, as a baseline")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    split = ROOT / "results" / "v2_1" / "test_split.csv"
    rows = list(csv.DictReader(open(split)))
    millet = [r for r in rows if r["label"] != "Not millet"]
    neg = [r for r in rows if r["label"] == "Not millet"]
    random.Random(42).shuffle(millet)
    random.Random(42).shuffle(neg)
    millet, neg = millet[:args.n], neg[:args.n_neg]

    model = PearlMilletDiseaseModel()
    cam_w = hm.CamWeights(ROOT / "artifacts" / "disease_v2.onnx")
    recs = []
    for i, r in enumerate(millet + neg):
        if i % 50 == 0:
            print(f"  {i}/{len(millet) + len(neg)}", flush=True)
        try:
            x = model._tensor(r["path"])
            logits, emb, feats = model.session.run(["logits", "embedding", "features"], {"image": x})
        except Exception:  # noqa: BLE001
            continue
        z = logits[0] - logits[0].max()
        p = np.exp(z) / np.exp(z).sum()
        cls = int(p.argmax())
        m = hm.upsample(hm.cam(feats[0], cls, cam_w), (224, 224))
        st = hm.attention_stats(m)
        pred = model.predict_from_image(r["path"], check_quality=False)
        recs.append({"path": r["path"], "label": r["label"], "source": r["source"].split(":")[0],
                     "predicted": pred["disease"], "correct": pred["disease"] == r["label"],
                     "is_millet": r["label"] != "Not millet", **st})

    def stats(sel):
        b = [x["border_share"] for x in sel]
        t = [x["top10pct_share"] for x in sel]
        if not b:
            return None
        return {"photos": len(b),
                "border_share_mean": round(float(np.mean(b)), 4),
                "border_share_median": round(float(np.median(b)), 4),
                "top10pct_share_mean": round(float(np.mean(t)), 4)}

    mil = [r for r in recs if r["is_millet"]]
    report = {
        "photos": len(recs),
        "what_border_share_means": ("share of the heat in the outer ring (44% of the area); "
                                    "about 0.44 means attention spread evenly over the whole photo"),
        "all_millet": stats(mil),
        "not_millet_baseline": stats([r for r in recs if not r["is_millet"]]),
        "by_class": {c: stats([r for r in mil if r["label"] == c])
                     for c in sorted({r["label"] for r in mil})},
        "by_source": {s: stats([r for r in mil if r["source"] == s])
                      for s in sorted({r["source"] for r in mil})},
        "correct": stats([r for r in mil if r["correct"]]),
        "wrong": stats([r for r in mil if not r["correct"]]),
    }
    print(json.dumps(report, indent=2))
    (ROOT / "results" / "heatmap_study.json").write_text(json.dumps(
        {**report, "per_photo": recs}, indent=2))

    _figure(mil, model, cam_w)
    print("wrote", ROOT / "results" / "heatmap_study.json")


def _figure(recs, model, cam_w) -> None:
    """A grid: one correctly classified example per class and source, photo + heatmap."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image, ImageOps

    picks = []
    seen = set()
    for r in recs:
        key = (r["label"], r["source"])
        if r["correct"] and key not in seen:
            seen.add(key)
            picks.append(r)
    picks = picks[:8]
    if not picks:
        return
    fig, axes = plt.subplots(2, len(picks), figsize=(2.3 * len(picks), 5.6))
    axes = np.atleast_2d(axes)
    for j, r in enumerate(picks):
        x = model._tensor(r["path"])
        _, _, feats = model.session.run(["logits", "embedding", "features"], {"image": x})
        cls = model.millet.index(r["label"]) if r["label"] in model.millet else 0
        base = ImageOps.exif_transpose(Image.open(r["path"])).convert("RGB").resize((224, 224))
        over = hm.overlay(r["path"], feats[0], cls, cam_w, size=224)
        axes[0, j].imshow(base)
        axes[0, j].set_title(f"{r['label']}\n{r['source']}", fontsize=8)
        axes[1, j].imshow(over)
        axes[1, j].set_xlabel(f"border {r['border_share']:.2f}", fontsize=8)
        for i in (0, 1):
            axes[i, j].set_xticks([]); axes[i, j].set_yticks([])
    axes[0, 0].set_ylabel("photo", fontsize=9)
    axes[1, 0].set_ylabel("where the model looked", fontsize=9)
    fig.suptitle("Module 6: Grad-CAM, what the disease model uses to decide\n"
                 "red = the pixels that decided the answer; border = share of attention in the outer ring "
                 "(0.44 would be attention spread evenly)", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    p = ROOT / "results" / "heatmap_examples.png"
    fig.savefig(p, dpi=150)
    print("wrote", p)


if __name__ == "__main__":
    main()
