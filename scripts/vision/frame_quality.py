"""Optional no-reference frame quality scoring used to avoid poor keyframes."""

from __future__ import annotations

import importlib.util
from pathlib import Path


LOW_QUALITY_SCORE = 0.35


def score_image(path: Path) -> dict | None:
    """Return 0..1 sharpness/contrast/exposure score, or None without Pillow/numpy."""
    if importlib.util.find_spec("PIL") is None or importlib.util.find_spec("numpy") is None:
        return None
    try:
        import numpy as np
        from PIL import Image

        with Image.open(path) as image:
            gray = image.convert("L")
            gray.thumbnail((640, 640))
            values = np.asarray(gray, dtype=np.float32)
        if values.size == 0:
            return None
        mean = float(values.mean())
        contrast = float(values.std())
        sharpness = _sharpness(values)
        brightness_score = max(0.0, 1.0 - abs(mean - 128.0) / 128.0)
        score = (
            0.60 * min(1.0, sharpness / 500.0)
            + 0.30 * min(1.0, contrast / 60.0)
            + 0.10 * brightness_score
        )
        return {
            "score": round(float(score), 4),
            "sharpness": round(sharpness, 3),
            "contrast": round(contrast, 3),
            "brightness": round(mean, 3),
        }
    except (OSError, ValueError, ImportError):
        return None


def _sharpness(values) -> float:
    try:
        import cv2

        laplacian = cv2.Laplacian(values, cv2.CV_32F)
        return float(laplacian.var())
    except Exception:
        import numpy as np

        dx = np.diff(values, axis=1)
        dy = np.diff(values, axis=0)
        return float(dx.var() + dy.var())
