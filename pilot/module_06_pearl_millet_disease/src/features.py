"""Image preprocessing for the Module 6 CNN model (v3 to v5).

The ONNX model takes float32[N, 3, 224, 224] with RGB values in 0-1.
Mean/std normalisation is inside the ONNX graph, so an app only has to:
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

