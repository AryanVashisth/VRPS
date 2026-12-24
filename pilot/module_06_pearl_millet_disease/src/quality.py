"""Photo quality check for Module 6, run BEFORE the disease model.

Why: a blurred, dark, washed-out or far-away photo gives either a wrong disease or a
confusing "No pearl millet leaf detected". Telling the farmer what is wrong with the
photo is more useful than either.

Four measurements, all on the 224x224 image the model itself sees:

  sharpness   variance of the Laplacian of the grey image (standard blur measure,
              Pech-Pacheco et al. 2000, "Diatom autofocusing in brightfield microscopy")
  brightness  mean of the grey image, 0-255
  clipping    share of pixels at 250-255 in any channel (blown-out highlights)
  leaf_share  share of pixels whose hue is green/yellow-green AND which are not very
              dark, as a stand-in for "the leaf fills the frame"

Thresholds are NOT guesses: calibrate.py reads every training photo, measures the same
four numbers, and writes the percentiles into artifacts/quality.json. The check then
rejects a photo only if it is worse than almost every photo the model was trained on,
so a photo the model can actually handle is never turned away.

Each failure returns a specific instruction ("hold the phone still", "move closer").
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import numpy as np
from PIL import Image, ImageOps

_ART = Path(__file__).resolve().parents[1] / "artifacts"
SIZE = (224, 224)

# Fallback thresholds, used only if artifacts/quality.json is missing. The calibrated
# file is what ships; these keep the module working on a fresh checkout.
DEFAULT_LIMITS = {
    "min_sharpness": 20.0,
    "min_brightness": 40.0,
    "max_brightness": 225.0,
    "max_clipping": 0.30,
    "min_leaf_share": 0.10,
}

MESSAGES = {
    "blurred": "The photo is blurred. Hold the phone still, tap the screen on the leaf to focus, and take it again.",
    "dark": "The photo is too dark. Take it in daylight, or move out of the shadow.",
    "bright": "The photo is too bright. Keep the sun behind you, not behind the leaf.",
    "glare": "Strong glare or reflection on the leaf. Move slightly so the sunlight does not fall straight on it.",
    "far": "The leaf is too small in the photo. Move closer so one leaf fills most of the frame.",
}


def _grey(a: np.ndarray) -> np.ndarray:
    return a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)


def _laplacian_var(g: np.ndarray) -> float:
    """Variance of the 4-neighbour Laplacian; low variance means few edges, i.e. blur."""
    lap = (-4.0 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())


def _leaf_share(a: np.ndarray) -> float:
    """Share of pixels that look like plant tissue: green to yellow hue, not near-black.

    Diseased tissue is brown or orange, so the hue window is wide on the warm side and
    the test is deliberately loose: it is meant to catch "leaf is far away / tiny in a
    big background", not to segment the leaf precisely.
    """
    mx = a.max(2)
    mn = a.min(2)
    v = mx / 255.0
    s = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    # hue in degrees (0 = red, 120 = green)
    d = np.maximum(mx - mn, 1e-6)
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    plant = (h >= 20) & (h <= 180) & (v > 0.15) & (s > 0.12)
    return float(plant.mean())


def measure(path) -> Dict[str, float]:
    """The four numbers, on the same 224x224 image the model sees."""
    src = path if isinstance(path, Image.Image) else ImageOps.exif_transpose(Image.open(path))
    im = src.convert("RGB").resize(SIZE, Image.BILINEAR)
    a = np.asarray(im, dtype=np.float32)
    g = _grey(a)
    return {
        "sharpness": round(_laplacian_var(g), 2),
        "brightness": round(float(g.mean()), 2),
        "clipping": round(float((a >= 250).any(2).mean()), 4),
        "leaf_share": round(_leaf_share(a), 4),
    }


def limits() -> Dict[str, float]:
    f = _ART / "quality.json"
    if f.exists():
        return json.loads(f.read_text())["limits"]
    return dict(DEFAULT_LIMITS)


def check(path, lim: Dict[str, float] | None = None) -> Dict:
    """Judge one photo. Returns ok=True/False, the problems found and what to do."""
    lim = lim or limits()
    m = measure(path)
    problems = []
    if m["sharpness"] < lim["min_sharpness"]:
        problems.append("blurred")
    if m["brightness"] < lim["min_brightness"]:
        problems.append("dark")
    elif m["brightness"] > lim["max_brightness"]:
        problems.append("bright")
    if m["clipping"] > lim["max_clipping"]:
        problems.append("glare")
    if m["leaf_share"] < lim["min_leaf_share"]:
        problems.append("far")
    return {
        "ok": not problems,
        "problems": problems,
        "advice": [MESSAGES[p] for p in problems],
        "measurements": m,
        "limits": lim,
    }
