"""Image measurements for severity and multi-region scanning (Module 6 add-on).

Two things, both on top of the existing model and both labelled INDICATIVE in the app:

1. visible_symptom_share(img)
   The share of leaf tissue in the photo that is not green. Leaf tissue = green pixels
   plus any non-green pixels enclosed by green tissue (spots, pustules and lesions sit
   inside the leaf; soil and sky touch the photo border). Enclosed non-green pixels are
   found by flood-filling the non-green area from the border: whatever the flood does not
   reach is surrounded by leaf. This is the usual "percent diseased leaf area" idea
   (ICRISAT IB89 scores rust as % leaf area), done with colour only. It has NOT been
   checked against field-scored severity, so the app shows it as an estimate.

   Known blind spots: lesions on the leaf edge touch the background and are missed;
   uniform yellowing (downy mildew, nitrogen deficiency) has no green rim and is read as
   background, so the number is a floor, not a measurement.

2. scan_regions(model, img)
   The model was trained on single-leaf close-ups. A photo with several leaves is cut
   into an overlapping 3x3 grid; tiles with too little plant tissue are skipped, and each
   remaining tile goes through the SAME model and gates as a normal photo. The result is
   the share of analysed regions with each answer. Regions are not leaves: counting
   individual leaves needs a detection model trained on annotated leaves, which this
   project does not have. The share applies to this photo only, never to the field.
"""
from __future__ import annotations

from typing import Dict, List

import numpy as np
from PIL import Image, ImageOps

SIZE = 224


def _hsv(a: np.ndarray):
    mx, mn = a.max(2), a.min(2)
    d = np.maximum(mx - mn, 1e-6)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    return h, s, mx / 255.0


def _flood_from_border(mask: np.ndarray) -> np.ndarray:
    """Pixels of `mask` connected (4-neighbour) to the image border."""
    reach = np.zeros_like(mask)
    reach[0, :], reach[-1, :], reach[:, 0], reach[:, -1] = mask[0, :], mask[-1, :], mask[:, 0], mask[:, -1]
    while True:
        grow = reach.copy()
        grow[1:, :] |= reach[:-1, :]
        grow[:-1, :] |= reach[1:, :]
        grow[:, 1:] |= reach[:, :-1]
        grow[:, :-1] |= reach[:, 1:]
        grow &= mask
        if np.array_equal(grow, reach):
            return reach
        reach = grow


def load(path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def visible_symptom_share(img: Image.Image) -> Dict:
    a = np.asarray(img.resize((SIZE, SIZE), Image.BILINEAR), dtype=np.float32)
    h, s, v = _hsv(a)
    green = (h >= 65) & (h <= 170) & (s > 0.15) & (v > 0.15)
    non_green = ~green
    enclosed = non_green & ~_flood_from_border(non_green)
    leaf = green | enclosed
    leaf_px = int(leaf.sum())
    if leaf_px < 0.05 * leaf.size:
        return {"available": False, "reason": "too little green leaf tissue in the photo to measure"}
    share = float(enclosed.sum() / leaf_px)
    return {
        "available": True,
        "symptom_share": round(share, 4),
        "leaf_pixels_share": round(leaf_px / leaf.size, 4),
        "method_en": "Share of leaf tissue that is not green (spots enclosed by green tissue). "
                     "Colour-only estimate; not validated against field-scored severity.",
    }


# Bands for the image estimate. Project settings (not from a source), shown as such in the app.
SEVERITY_BANDS = [(0.05, "trace"), (0.15, "low"), (0.30, "moderate"), (1.01, "high")]
SEVERITY_BASIS_EN = ("Bands are this project's settings for the image estimate: under 5% of leaf area = trace, "
                     "5-15% low, 15-30% moderate, above 30% high. They are not a published severity scale.")


def severity_from(diagnosis: Dict, symptom: Dict, regions: Dict | None) -> Dict:
    """Combine what the photo shows into one severity block. Never invents a value."""
    status = diagnosis.get("status")
    if status != "ok":
        return {"level": "unknown", "reason_en": "No confirmed diagnosis for this photo, so no severity is given."}
    if diagnosis.get("disease") == "Healthy":
        return {"level": "none", "reason_en": "The model found no disease on this leaf.",
                "symptom_share": symptom.get("symptom_share")}
    if not symptom.get("available"):
        return {"level": "unknown", "reason_en": symptom.get("reason", "not measurable")}
    share = symptom["symptom_share"]
    level = next(name for cut, name in SEVERITY_BANDS if share < cut)
    out = {"level": level, "symptom_share": share, "basis_en": SEVERITY_BASIS_EN,
           "method_en": symptom["method_en"], "indicative": True}
    if regions and regions.get("analysed"):
        out["affected_region_share"] = regions.get("diseased_share")
    return out


def scan_regions(model, img: Image.Image, grid: int = 3, overlap: float = 0.25,
                 min_plant_share: float | None = None) -> Dict:
    """Run the existing model on overlapping tiles. Returns per-tile answers and shares."""
    try:
        from . import quality as q
    except ImportError:
        import quality as q
    W, H = img.size
    tw, th = W / grid, H / grid
    pad_w, pad_h = tw * overlap, th * overlap
    lim = model.quality_limits
    min_plant = lim["min_leaf_share"] if min_plant_share is None else min_plant_share
    tiles: List[Dict] = []
    for r in range(grid):
        for c in range(grid):
            box = (max(0, int(c * tw - pad_w)), max(0, int(r * th - pad_h)),
                   min(W, int((c + 1) * tw + pad_w)), min(H, int((r + 1) * th + pad_h)))
            crop = img.crop(box)
            a = np.asarray(crop.resize((SIZE, SIZE), Image.BILINEAR), dtype=np.float32)
            plant = q._leaf_share(a)
            entry = {"row": r, "col": c, "box": box, "plant_share": round(plant, 3)}
            if plant < min_plant:
                entry["status"] = "skipped"
                entry["reason"] = "little plant tissue"
                tiles.append(entry)
                continue
            res = model.predict_image_obj(crop, check_quality=False)
            entry.update({"status": res["status"], "disease": res["disease"],
                          "confidence": res.get("confidence")})
            tiles.append(entry)
    analysed = [t for t in tiles if t["status"] in ("ok", "uncertain", "no_millet")]
    confident = [t for t in analysed if t["status"] == "ok"]
    counts: Dict[str, int] = {}
    for t in confident:
        counts[t["disease"]] = counts.get(t["disease"], 0) + 1
    diseased = sum(n for d, n in counts.items() if d != "Healthy")
    return {
        "grid": grid,
        "tiles": tiles,
        "analysed": len(analysed),
        "confident": len(confident),
        "counts": counts,
        "diseased_share": round(diseased / len(confident), 3) if confident else None,
        "note_en": "Regions are overlapping squares of this photo, not individual leaves, and the share "
                   "is for this photo only - it says nothing about how much of the field is affected. "
                   "The model was trained on single-leaf photos; per-region answers are indicative.",
    }
