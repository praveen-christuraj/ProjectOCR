"""Image preprocessing — OCRmyPDF-inspired: deskew, denoise, binarize, upscale.

Falls back gracefully to PIL-only operations when OpenCV is unavailable.
"""
from __future__ import annotations

from PIL import Image, ImageFilter, ImageOps

try:
    import cv2  # type: ignore
    import numpy as np

    HAS_CV2 = True
except Exception:  # pragma: no cover
    HAS_CV2 = False
    np = None  # type: ignore


def _deskew_cv2(img):
    """Estimate skew angle via minAreaRect and rotate."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = cv2.findNonZero(bw)
    if coords is None or len(coords) < 10:
        return img, 0.0
    rect = cv2.minAreaRect(coords)
    angle = rect[2]
    # OpenCV versions report angles in either [-90, 0) or [0, 90].
    if angle > 45:
        angle -= 90
    elif angle < -45:
        angle += 90
    if abs(angle) > 15:
        return img, 0.0
    if abs(angle) < 0.5:
        return img, 0.0
    (h, w) = img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return rotated, float(angle)


def preprocess_image(
    image: Image.Image,
    deskew: bool = True,
    denoise: bool = True,
    binarize: bool = False,
    upscale: bool = False,
) -> tuple[Image.Image, dict]:
    """Return (processed PIL image, info dict)."""
    info: dict = {"deskew_angle": 0.0, "preprocessed": False}
    img = image.convert("RGB")

    if HAS_CV2:
        import numpy as np

        arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        if deskew:
            arr, angle = _deskew_cv2(arr)
            info["deskew_angle"] = round(angle, 2)
        if denoise:
            arr = cv2.fastNlMeansDenoisingColored(arr, None, 10, 10, 7, 21)
        if binarize:
            gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
            arr = cv2.adaptiveThreshold(
                gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10
            )
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
        img = Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))
        info["preprocessed"] = True
    else:
        # PIL fallback
        if denoise:
            img = img.filter(ImageFilter.MedianFilter(size=3))
        if binarize:
            img = img.convert("L").point(lambda x: 255 if x > 140 else 0).convert("RGB")
        info["preprocessed"] = True

    if upscale:
        w, h = img.size
        img = img.resize((w * 2, h * 2), Image.LANCZOS)
        info["upscaled"] = True

    # Gentle contrast boost helps OCR on low-contrast scans
    try:
        img = ImageOps.autocontrast(img, cutoff=1)
    except Exception:
        pass
    return img, info
