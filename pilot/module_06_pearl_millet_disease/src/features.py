"""Image preprocessing for the Module 6 CNN model (v3 and v4).

The ONNX model takes float32[N, 3, 224, 224] with RGB values in 0-1.
ImageNet mean/std normalisation is inside the ONNX graph, so an app only has to:
open as RGB, resize to 224x224 (bilinear, no crop), divide by 255, HWC -> CHW.
Training and inference both call image_array(), so they match exactly.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps

IMAGE_SIZE = 224


def load_rgb(path) -> Image.Image:
    image = Image.open(path)
    image = ImageOps.exif_transpose(image)  # phone photos: respect rotation tag
    return image.convert("RGB")


def image_array(image) -> np.ndarray:
    """PIL image or path -> float32[3, 224, 224] in 0-1."""
    if not isinstance(image, Image.Image):
        image = load_rgb(image)
    image = image.resize((IMAGE_SIZE, IMAGE_SIZE), Image.BILINEAR)
    return (np.asarray(image, dtype=np.float32) / 255.0).transpose(2, 0, 1)


def augmentations(image: Image.Image) -> list[Image.Image]:
    """Fixed, deterministic variants used to stretch the small PESGL classes."""
    w, h = image.size
    crop = image.crop((int(w * 0.08), int(h * 0.08), int(w * 0.92), int(h * 0.92)))
    return [
        ImageOps.mirror(image),
        ImageOps.flip(image),
        image.rotate(90, expand=True),
        image.rotate(270, expand=True),
        image.rotate(180),
        crop,
        ImageOps.mirror(crop),
        ImageOps.autocontrast(image, cutoff=1),
    ]
