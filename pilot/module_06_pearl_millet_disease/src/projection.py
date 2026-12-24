"""Two illustrations of where this leaf could go: left alone, and looked after.

IMPORTANT, and stated on every image: these are DRAWINGS, not photographs and not
predictions. Nothing here runs a model. The farmer's own photo is taken, the symptom
area that severity.py already measures is found, and that area is made to grow (no
action) or shrink (looked after). The purpose is to show the DIRECTION the two choices
lead in, in a form a farmer can read at a glance.

Why a drawing can be honest:
  * every image carries a burnt-in caption saying it is an illustration;
  * the growth and shrink rates are project settings, written into the output next to
    the picture, not a measured rate of lesion expansion;
  * the "no action" side is anchored to one sourced fact - the disease's own cycle
    length from ICRISAT IB89 (downy mildew: about 7 days from spore to spore), so the
    steps are spaced one cycle apart where the source gives one;
  * nothing is drawn when the photo gave no confirmed disease or no measurable leaf.

How the drawing works, in one line each:
  no action  - the symptom mask is spread outward a few pixels per step (a blur-and-
               threshold grow), recoloured toward dry brown, and the whole leaf is
               shifted slightly toward yellow as tissue dies;
  looked after - the mask is eaten back from its edges, lesion colour is faded toward
               the surrounding leaf, and the leaf is shifted slightly back to green.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    from . import severity as sev
except ImportError:
    import severity as sev

SIZE = 384
# Project settings. Shown in the app next to the pictures.
GROW_PX = 6          # how far the affected area spreads outward per step, no action
SHRINK_PX = 4        # how far it is eaten back per step, looked after
DEAD = np.array([96, 68, 34], dtype=np.float32)   # dry brown of dead tissue
CAPTION_NO = "ILLUSTRATION - not a photo"
CAPTION_OK = "ILLUSTRATION - not a photo"


def _masks(img: Image.Image) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(rgb float array, symptom mask, leaf mask) at SIZE, using severity.py's own rule."""
    a = np.asarray(img.resize((SIZE, SIZE), Image.BILINEAR).convert("RGB"), dtype=np.float32)
    h, s, v = sev._hsv(a)
    green = (h >= 65) & (h <= 170) & (s > 0.15) & (v > 0.15)
    non_green = ~green
    enclosed = non_green & ~sev._flood_from_border(non_green)
    return a, enclosed, green | enclosed


def _spread(mask: np.ndarray, px: int) -> np.ndarray:
    """Grow a mask outward by about px pixels (blur, then threshold)."""
    m = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(px))
    return np.asarray(m, dtype=np.float32) / 255.0 > 0.18


def _eat(mask: np.ndarray, px: int) -> np.ndarray:
    """Shrink a mask inward by about px pixels (the same trick on the inverse)."""
    return ~_spread(~mask, px)


def _caption(im: Image.Image, text: str, sub: str) -> Image.Image:
    d = ImageDraw.Draw(im, "RGBA")
    try:
        f1 = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 15)
        f2 = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 13)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    d.rectangle([0, im.height - 44, im.width, im.height], fill=(20, 32, 26, 215))
    d.text((9, im.height - 39), text, font=f1, fill=(255, 255, 255, 255))
    d.text((9, im.height - 21), sub, font=f2, fill=(226, 230, 222, 255))
    return im


def _frame(base: np.ndarray, leaf: np.ndarray, mask: np.ndarray, worse: bool, strength: float) -> Image.Image:
    out = base.copy()
    m = mask[..., None].astype(np.float32)
    if worse:
        # affected tissue dries toward brown; the rest of the leaf loses a little green
        out = out * (1 - m * strength) + DEAD * (m * strength)
        tint = leaf[..., None] & ~mask[..., None]
        out = np.where(tint, out * np.array([1.0, 0.985, 0.93], dtype=np.float32) ** (strength * 6), out)
    else:
        # lesions fade toward the colour of the leaf around them; the leaf greens up
        healthy = np.where(mask[..., None], 0, base)
        w = np.asarray(Image.fromarray(((~mask) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(14)),
                       dtype=np.float32)[..., None] / 255.0
        blurred = np.stack([np.asarray(Image.fromarray(healthy[..., c].astype(np.uint8))
                                       .filter(ImageFilter.GaussianBlur(14)), dtype=np.float32) for c in range(3)], -1)
        around = blurred / np.maximum(w, 1e-3)          # average colour of nearby healthy tissue
        out = out * (1 - m * strength) + around * (m * strength)
        out = np.where(leaf[..., None], out * np.array([0.99, 1.012, 0.99], dtype=np.float32) ** (strength * 4), out)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def project(img: Image.Image, disease: str, symptom_share: float, cycle_days: int | None,
            steps: int = 3) -> Dict:
    """Two illustrated series from one photo. Returns PIL images and the words for them."""
    base, mask, leaf = _masks(img)
    day = cycle_days or 7
    out: Dict[str, List[dict]] = {"no_action": [], "with_care": []}
    grown, shrunk = mask.copy(), mask.copy()
    share_no, share_ok = [], []
    for i in range(1, steps + 1):
        grown = _spread(grown, GROW_PX)
        shrunk = _eat(shrunk, SHRINK_PX)
        leaf_px = max(1, int(leaf.sum()))
        share_no.append(float((grown & leaf).sum() / leaf_px))
        share_ok.append(float((shrunk & leaf).sum() / leaf_px))
        d = day * i
        im = _frame(base, leaf, grown & leaf, True, min(0.9, 0.45 + 0.2 * i))
        out["no_action"].append({"day": d, "image": _caption(im, f"If nothing is done - day {d}", CAPTION_NO),
                                 "symptom_share": round(share_no[-1], 3)})
        im = _frame(base, leaf, mask & ~shrunk, False, min(0.95, 0.5 + 0.22 * i))
        out["with_care"].append({"day": d, "image": _caption(im, f"If managed - day {d}", CAPTION_OK),
                                 "symptom_share": round(share_ok[-1], 3)})
    today = Image.fromarray(base.astype(np.uint8))
    return {
        "today": {"day": 0, "image": _caption(today, "Your photo today", f"{round(symptom_share * 100, 1)}% of leaf affected"),
                  "symptom_share": round(symptom_share, 3)},
        "no_action": out["no_action"],
        "with_care": out["with_care"],
        "step_days": day,
        "disease": disease,
        "cycle_sourced": cycle_days is not None,
        "explain_en": (
            f"Both strips start from your own photo. The affected area is grown by about {GROW_PX} pixels a step on "
            f"the left and eaten back by about {SHRINK_PX} on the right"
            + (f", one step per {day}-day disease cycle (ICRISAT)." if cycle_days else
               f", one step per {day} days (no cycle length is published for {disease.lower()}, so 7 days is used).")),
        "warning_en": "These two pictures are drawings made from your photo to show the direction each choice leads "
                      "in. They are not photographs, not predictions, and the speed shown is a drawing setting, not "
                      "a measured rate. What actually happens depends on the weather, the variety and what you do.",
        "basis": "project",
    }
