"""Grad-CAM heatmap for Module 6: which part of the leaf decided the answer.

Two uses:
  * farmer: the app can show where the model was looking, so the result can be judged.
  * report: it shows whether the model reads the lesions or the background. The photo
    sources in this module look very different from each other (Roboflow crops,
    field photos, PESGL whole ears), so "is it learning the background?" is a real
    question, and this answers it with a picture.

No autograd is needed. The network is

    F (960x7x7)  ->  GlobalAveragePool  ->  a (960)
                 ->  Gemm(embed.W, embed.b) -> z (1280) -> HardSwish -> h
                 ->  Gemm(head.W, head.b)   -> logits (5)

Everything after the feature map is linear except one elementwise HardSwish, whose
derivative is known, so the gradient of a logit with respect to the feature map is
exact in closed form:

    d logit_c / d a_k = sum_j  head.W[c, j] * hardswish'(z_j) * embed.W[j, k]
    d a_k / d F[k, i, j] = 1 / (H*W)        (global average pool)

The gradient is the same at every spatial position, so the usual Grad-CAM weighting
(spatial mean of the gradient) reduces to those per-channel numbers, and

    CAM = relu( sum_k  g_k * F[k, :, :] )

is the exact Grad-CAM of Selvaraju et al. 2017 for this architecture, not an
approximation. It is computed from the ONNX weights, so it always matches the model
that is actually shipped.

The three weight arrays are cached in ``artifacts/cam_weights.npz`` together with the
SHA-256 of the model file they came from, so reading them needs only NumPy. The
``onnx`` package is used solely to write that cache (``python -m src.heatmap --export``),
and the cache is refused if the model file has changed since, rather than explaining a
model with another model's weights.

hardswish'(z) = 0 for z <= -3, 1 for z >= 3, else (2z + 3) / 6.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"


def _hardswish_grad(z: np.ndarray) -> np.ndarray:
    return np.where(z <= -3, 0.0, np.where(z >= 3, 1.0, (2 * z + 3) / 6)).astype(np.float32)


KEYS = ("embed.0.weight", "embed.0.bias", "head.weight")


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_initializers(onnx_path: Path) -> Dict[str, np.ndarray]:
    """The three arrays, straight out of the ONNX file. Needs the `onnx` package."""
    import onnx                      # noqa: PLC0415  (only needed when writing the cache)
    from onnx import numpy_helper    # noqa: PLC0415
    init = {i.name: numpy_helper.to_array(i) for i in onnx.load(str(onnx_path)).graph.initializer}
    return {k: np.ascontiguousarray(init[k], dtype=np.float32) for k in KEYS}


def export_weights(onnx_path: Path | None = None, out_path: Path | None = None) -> Path:
    """Write artifacts/cam_weights.npz from the model file. Run after retraining."""
    onnx_path = Path(onnx_path or (_ART / "disease_v2.onnx"))
    out_path = Path(out_path or (_ART / "cam_weights.npz"))
    w = read_initializers(onnx_path)
    np.savez(out_path, source_sha256=np.array(_sha256(onnx_path)),
             source_name=np.array(onnx_path.name), **{k.replace(".", "_"): v for k, v in w.items()})
    return out_path


class CamWeights:
    """embed.weight/bias and head.weight for the closed-form Grad-CAM.

    Loaded from artifacts/cam_weights.npz, which is written from the ONNX file by
    `export_weights`. Only NumPy is needed to read it; the dashboard and the module
    therefore do not need the `onnx` package to draw a heatmap. If the model file has
    changed since the cache was written, the cache is refused: a heatmap from stale
    weights would explain a model that is no longer there.
    """

    def __init__(self, onnx_path: Path | None = None, cache_path: Path | None = None) -> None:
        onnx_path = Path(onnx_path or (_ART / "disease_v2.onnx"))
        cache = Path(cache_path or (_ART / "cam_weights.npz"))
        w = None
        if cache.exists():
            z = np.load(cache, allow_pickle=False)
            if onnx_path.exists() and str(z["source_sha256"]) != _sha256(onnx_path):
                raise RuntimeError(
                    f"{cache.name} was written from a different {onnx_path.name}. "
                    f"Run `python -m src.heatmap --export` to refresh it.")
            w = {k: z[k.replace(".", "_")].astype(np.float32) for k in KEYS}
        else:
            w = read_initializers(onnx_path)   # no cache yet: fall back to the model file
        self.embed_w = w["embed.0.weight"]     # (1280, 960)
        self.embed_b = w["embed.0.bias"]       # (1280,)
        self.head_w = w["head.weight"]         # (5, 1280)

    def channel_weights(self, features: np.ndarray, class_index: int) -> np.ndarray:
        """g_k = d logit_c / d a_k, exact (see the module docstring)."""
        a = features.mean(axis=(1, 2))                       # (960,) global average pool
        z = self.embed_w @ a + self.embed_b                  # (1280,)
        return (self.head_w[class_index] * _hardswish_grad(z)) @ self.embed_w  # (960,)


def cam(features: np.ndarray, class_index: int, weights: CamWeights) -> np.ndarray:
    """Grad-CAM map for one photo, normalised to 0..1. features: (960, 7, 7)."""
    g = weights.channel_weights(features, class_index)
    m = np.tensordot(g, features, axes=(0, 0))               # (7, 7)
    m = np.maximum(m, 0)
    hi = float(m.max())
    return m / hi if hi > 0 else m


def upsample(m: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    """Bilinear resize of the small CAM to the display size, via PIL (no SciPy)."""
    from PIL import Image
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(size, Image.BILINEAR),
                      dtype=np.float32) / 255.0


# "cool to warm" colours: transparent green-blue for low, red/yellow for high attention
def colourise(m: np.ndarray) -> np.ndarray:
    """Map 0..1 to RGB. Low = blue, middle = yellow, high = red."""
    stops = np.array([[0, 0, 140], [0, 160, 190], [240, 220, 60], [220, 40, 20]], dtype=np.float32)
    pos = np.linspace(0, 1, len(stops))
    out = np.empty(m.shape + (3,), dtype=np.float32)
    for c in range(3):
        out[..., c] = np.interp(m, pos, stops[:, c])
    return out.astype(np.uint8)


def overlay(image_path, features: np.ndarray, class_index: int,
            weights: CamWeights | None = None, alpha: float = 0.45, size: int = 448):
    """A PIL image: the photo with the heatmap laid over it."""
    from PIL import Image, ImageOps
    weights = weights or CamWeights()
    m = upsample(cam(features, class_index, weights), (size, size))
    base = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB").resize((size, size), Image.BILINEAR)
    heat = colourise(m)
    # fade the overlay out where the model was not looking, so the leaf stays visible
    a = (alpha * m)[..., None]
    blend = np.asarray(base, dtype=np.float32) * (1 - a) + heat.astype(np.float32) * a
    return Image.fromarray(blend.astype(np.uint8))


def attention_stats(m: np.ndarray) -> Dict[str, float]:
    """How concentrated the attention is, and how much of it sits near the border.

    border_share is the share of the total heat in the outer ring (12.5% of the width
    on each side). A high value on many photos means the model is reading the
    background rather than the leaf.
    """
    h, w = m.shape
    bh, bw = max(1, h // 8), max(1, w // 8)
    mask = np.ones_like(m, dtype=bool)
    mask[bh:h - bh, bw:w - bw] = False
    tot = float(m.sum())
    flat = np.sort(m.ravel())[::-1]
    k = max(1, int(0.1 * flat.size))
    return {
        "border_share": round(float(m[mask].sum() / tot), 4) if tot > 0 else 0.0,
        "top10pct_share": round(float(flat[:k].sum() / tot), 4) if tot > 0 else 0.0,
        "peak_row": int(np.unravel_index(int(m.argmax()), m.shape)[0]),
        "peak_col": int(np.unravel_index(int(m.argmax()), m.shape)[1]),
    }


if __name__ == "__main__":
    import sys
    if "--export" in sys.argv:
        out = export_weights()
        print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    else:
        print("usage: python -m src.heatmap --export   (writes artifacts/cam_weights.npz)")
