"""Calibrate the photo-quality thresholds on the photos the model was trained on.

    python3 src/calibrate_quality.py            # writes artifacts/quality.json
    python3 src/calibrate_quality.py --check    # prints what the thresholds would reject

The rule: a photo is rejected only if it is worse than ~99% of the millet photos the
model learned from, so every threshold is a percentile of the training distribution,
not a number chosen by hand.

The percentile is taken PER PHOTO SOURCE and the most permissive value is kept, the
same rule the v2.1 "not millet" gate uses. Pooling the sources instead lets the two
big, tidy datasets (Roboflow, field) set the limits, and the small set of real field
photos (PESGL: whole ears, varied backgrounds) then fails en masse -- 46% of them,
when this was first calibrated pooled. Farmer photos look like PESGL, not like a
cropped dataset photo, so the limits must keep that source too:

    min_sharpness  = lowest  per-source 1st  percentile of sharpness
    min_brightness = lowest  per-source 1st  percentile, max_brightness = highest 99th
    max_clipping   = highest per-source 99th percentile
    min_leaf_share = lowest  per-source 1st  percentile

So >= ~99% of every source keeps passing. The check cannot block photos the model
handles well, but still catches a photo far outside anything it has seen.

--verify additionally runs the disease model on the test split and reports its
accuracy on photos that pass the check against those that fail, which is the evidence
that failing the check really does mean a worse prediction.

Numbers produced: results/quality.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from quality import check, measure  # noqa: E402
from train_cnn import millet_items, negative_items  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
PCT_LOW, PCT_HIGH = 1.0, 99.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="only report, do not write")
    ap.add_argument("--verify", action="store_true",
                    help="also run the disease model on the test split: accuracy when the check passes vs fails")
    args = ap.parse_args()

    items = millet_items()
    print(f"measuring {len(items)} millet training photos ...")
    rows = []
    for i, it in enumerate(items):
        if i % 500 == 0:
            print(f"  {i}/{len(items)}", flush=True)
        try:
            rows.append({**measure(it["path"]), "label": it["label"], "source": it["source"].split(":")[0]})
        except Exception as exc:  # noqa: BLE001  (unreadable file)
            print("  skipped", it["path"], exc)
    keys = ["sharpness", "brightness", "clipping", "leaf_share"]
    arr = {k: np.array([r[k] for r in rows], dtype=float) for k in keys}
    sources = sorted({r["source"] for r in rows})
    src_of = np.array([r["source"] for r in rows])

    # per-source percentiles, then the most permissive one (see the module docstring)
    per_source_pct = {}
    for s in sources:
        m = src_of == s
        per_source_pct[s] = {
            "n": int(m.sum()),
            "sharpness_p1": round(float(np.percentile(arr["sharpness"][m], PCT_LOW)), 2),
            "brightness_p1": round(float(np.percentile(arr["brightness"][m], PCT_LOW)), 2),
            "brightness_p99": round(float(np.percentile(arr["brightness"][m], PCT_HIGH)), 2),
            "clipping_p99": round(float(np.percentile(arr["clipping"][m], PCT_HIGH)), 4),
            "leaf_share_p1": round(float(np.percentile(arr["leaf_share"][m], PCT_LOW)), 4),
        }
    limits = {
        "min_sharpness": min(v["sharpness_p1"] for v in per_source_pct.values()),
        "min_brightness": min(v["brightness_p1"] for v in per_source_pct.values()),
        "max_brightness": max(v["brightness_p99"] for v in per_source_pct.values()),
        "max_clipping": max(v["clipping_p99"] for v in per_source_pct.values()),
        "min_leaf_share": min(v["leaf_share_p1"] for v in per_source_pct.values()),
    }
    print(json.dumps(per_source_pct, indent=2))
    print(json.dumps(limits, indent=2))

    # How many training photos would each rule turn away? (should be about 1% each)
    rejected = {}
    n = len(rows)
    for k, (col, op, lim) in {
        "blurred": ("sharpness", "<", limits["min_sharpness"]),
        "dark": ("brightness", "<", limits["min_brightness"]),
        "bright": ("brightness", ">", limits["max_brightness"]),
        "glare": ("clipping", ">", limits["max_clipping"]),
        "far": ("leaf_share", "<", limits["min_leaf_share"]),
    }.items():
        hit = arr[col] < lim if op == "<" else arr[col] > lim
        rejected[k] = f"{int(hit.sum())}/{n} ({100 * hit.mean():.1f}%)"
    any_hit = np.zeros(n, dtype=bool)
    for col, op, lim in [("sharpness", "<", limits["min_sharpness"]), ("brightness", "<", limits["min_brightness"]),
                         ("brightness", ">", limits["max_brightness"]), ("clipping", ">", limits["max_clipping"]),
                         ("leaf_share", "<", limits["min_leaf_share"])]:
        any_hit |= (arr[col] < lim) if op == "<" else (arr[col] > lim)
    print("training photos each rule would reject:", json.dumps(rejected, indent=2))
    print(f"rejected by at least one rule: {int(any_hit.sum())}/{n} ({100 * any_hit.mean():.1f}%)")

    per_source = {}
    for s in sorted({r["source"] for r in rows}):
        idx = np.array([r["source"] == s for r in rows])
        per_source[s] = f"{int(any_hit[idx].sum())}/{int(idx.sum())}"

    # Distribution of each measurement, for the report
    dist = {k: {p: round(float(np.percentile(arr[k], p)), 4) for p in (0, 1, 5, 25, 50, 75, 95, 99, 100)} for k in keys}

    report = {
        "photos_measured": n,
        "percentiles_used": {"low": PCT_LOW, "high": PCT_HIGH},
        "rule": "per-source percentile, most permissive kept",
        "per_source_percentiles": per_source_pct,
        "limits": limits,
        "training_photos_rejected_by_rule": rejected,
        "training_photos_rejected_by_any_rule": f"{int(any_hit.sum())}/{n}",
        "rejected_per_source": per_source,
        "distribution": dist,
    }

    # Sanity check on deliberately bad photos made from a good one
    sample = next((it["path"] for it in items if it["label"] != "Healthy"), items[0]["path"])
    report["synthetic_bad_photos"] = _synthetic(sample, limits)

    if args.verify:
        report["model_accuracy_by_quality"] = _verify(limits)
        report["degradation_study"] = _degradation(limits)

    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "quality.json").write_text(json.dumps(report, indent=2))
    if not args.check:
        ART.mkdir(exist_ok=True)
        (ART / "quality.json").write_text(json.dumps({
            "version": "1.0.0",
            "limits": limits,
            "rule": (f"each limit is the {PCT_LOW}th/{PCT_HIGH}th percentile of the millet training photos, "
                     "taken per photo source; the most permissive source value is kept"),
            "photos_measured": n,
        }, indent=2))
        print("wrote", ART / "quality.json")
    print("wrote", ROOT / "results" / "quality.json")


def _verify(limits: dict) -> dict:
    """Does failing the quality check actually mean a worse prediction?

    Runs the shipped disease model over the millet photos of the v2.1 test split and
    reports accuracy separately for photos that pass the check and photos that fail it.
    """
    import csv
    from infer import PearlMilletDiseaseModel

    split = ROOT / "results" / "v2_1" / "test_split.csv"
    if not split.exists():
        return {"error": f"{split} not found; run train_cnn.py first"}
    rows = [r for r in csv.DictReader(open(split)) if r["label"] != "Not millet"]
    model = PearlMilletDiseaseModel()
    buckets = {"pass": [0, 0], "fail": [0, 0]}
    by_problem: dict = {}
    for i, r in enumerate(rows):
        if i % 200 == 0:
            print(f"  verify {i}/{len(rows)}", flush=True)
        try:
            q = check(r["path"], limits)
            res = model.predict_from_image(r["path"])
        except Exception:  # noqa: BLE001
            continue
        ok = res.get("disease") == r["label"]
        b = "pass" if q["ok"] else "fail"
        buckets[b][0] += int(ok)
        buckets[b][1] += 1
        for p in q["problems"]:
            d = by_problem.setdefault(p, [0, 0])
            d[0] += int(ok)
            d[1] += 1
    out = {b: {"correct": a, "photos": t, "accuracy": round(a / t, 4) if t else None} for b, (a, t) in buckets.items()}
    out["by_problem"] = {p: {"correct": a, "photos": t, "accuracy": round(a / t, 4) if t else None}
                         for p, (a, t) in sorted(by_problem.items())}
    print("accuracy by quality:", json.dumps(out, indent=1))
    return out


def _degradation(limits: dict, n_photos: int = 120) -> dict:
    """Does the check fire at the point where the model starts failing?

    The dataset's own photos are all usable, so _verify cannot show the check is
    worth having. This takes clean test photos and makes them steadily worse --
    blur, darkness, distance -- exactly the way a farmer's photo goes wrong, and
    records at each step how often the model is still right and how often the check
    has fired. A useful check fires at or before the accuracy drops.
    """
    import csv
    import random
    import tempfile
    from PIL import Image, ImageEnhance, ImageFilter
    from infer import PearlMilletDiseaseModel

    split = ROOT / "results" / "v2_1" / "test_split.csv"
    if not split.exists():
        return {"error": f"{split} not found"}
    rows = [r for r in csv.DictReader(open(split)) if r["label"] != "Not millet"]
    rows = [r for r in rows if check(r["path"], limits)["ok"]]  # start from photos that pass
    random.Random(42).shuffle(rows)
    rows = rows[:n_photos]
    model = PearlMilletDiseaseModel()

    steps = {
        "blur_radius_px": [0, 1, 2, 3, 4, 6, 8],
        "brightness_factor": [1.0, 0.6, 0.4, 0.3, 0.2, 0.15, 0.1],
        "leaf_shrink_factor": [1.0, 0.5, 0.35, 0.25, 0.15, 0.1],
    }
    out: dict = {"photos": len(rows), "note": "started from test photos that pass the check"}
    with tempfile.TemporaryDirectory() as d:
        for kind, values in steps.items():
            out[kind] = []
            for v in values:
                correct = flagged = rejected_not_millet = total = 0
                for i, r in enumerate(rows):
                    im = Image.open(r["path"]).convert("RGB")
                    if kind == "blur_radius_px" and v:
                        im = im.filter(ImageFilter.GaussianBlur(v))
                    elif kind == "brightness_factor" and v != 1.0:
                        im = ImageEnhance.Brightness(im).enhance(v)
                    elif kind == "leaf_shrink_factor" and v != 1.0:
                        im = _shrink(im, v)
                    p = Path(d) / f"{kind}_{i}.jpg"
                    im.save(p, quality=92)
                    try:
                        q = check(p, limits)
                        res = model.predict_from_image(p)
                    except Exception:  # noqa: BLE001
                        continue
                    total += 1
                    correct += int(res.get("disease") == r["label"])
                    flagged += int(not q["ok"])
                    rejected_not_millet += int(res.get("status") == "no_millet")
                out[kind].append({
                    "value": v, "photos": total,
                    "model_correct": round(correct / total, 3) if total else None,
                    "quality_check_fired": round(flagged / total, 3) if total else None,
                    "model_said_no_millet": round(rejected_not_millet / total, 3) if total else None,
                })
                print(f"  {kind}={v}: correct {correct}/{total}, check fired {flagged}/{total}", flush=True)
    return out


def _shrink(im, factor: float):
    """Leaf smaller in the frame, on a neutral background: the "stood too far" case."""
    from PIL import Image
    w, h = im.size
    canvas = Image.new("RGB", (w, h), (130, 128, 125))
    sw, sh = max(1, int(w * factor)), max(1, int(h * factor))
    canvas.paste(im.resize((sw, sh), Image.LANCZOS), ((w - sw) // 2, (h - sh) // 2))
    return canvas


def _synthetic(path: str, limits: dict) -> dict:
    """Blur / darken / brighten / shrink one real photo and confirm the check catches it."""
    from PIL import Image, ImageEnhance, ImageFilter
    import tempfile
    im = Image.open(path).convert("RGB")
    cases = {
        "original": im,
        "blurred": im.filter(ImageFilter.GaussianBlur(6)),
        "dark": ImageEnhance.Brightness(im).enhance(0.15),
        "bright": ImageEnhance.Brightness(im).enhance(3.0),
        "far_away": _paste_small(im),
    }
    out = {}
    with tempfile.TemporaryDirectory() as d:
        for name, img in cases.items():
            p = Path(d) / f"{name}.jpg"
            img.save(p, quality=92)
            r = check(p, limits)
            out[name] = {"ok": r["ok"], "problems": r["problems"], "measurements": r["measurements"]}
    return out


def _paste_small(im):
    from PIL import Image
    w, h = im.size
    canvas = Image.new("RGB", (w, h), (120, 120, 125))  # leaf small on a grey background
    small = im.resize((w // 6, h // 6), Image.LANCZOS)
    canvas.paste(small, (w // 2 - w // 12, h // 2 - h // 12))
    return canvas


if __name__ == "__main__":
    main()
