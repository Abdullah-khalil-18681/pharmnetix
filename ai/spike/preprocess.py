"""Phone-photo clean-up before OCR (REQ-IVP-02): orientation, page crop, deskew, scale.

Every step is conservative: if a step is not confident (e.g. no clear page outline), the image
passes through unchanged rather than being distorted.

Spike findings on real (WhatsApp-compressed, 1204x1600) invoice photos:
- upscaling to ~2400 px wide is the single biggest OCR win (Tesseract wants larger glyphs);
- CLAHE contrast and adaptive thresholding made Tesseract WORSE; plain grayscale is best;
- edge-based page detection fails on patterned table cloths; a paper-colour mask is the fallback;
- staff photograph invoices upside down / sideways: orientation is detected and verified.
"""

from pathlib import Path

import cv2
import numpy as np
import pytesseract
from numpy.typing import NDArray
from PIL import Image, ImageOps

Img = NDArray[np.uint8]

_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
if _TESSERACT.exists():
    pytesseract.pytesseract.tesseract_cmd = str(_TESSERACT)

MAX_SIDE = 2200  # downscale very large photos first (speed)
OCR_WIDTH = 2400  # then make the page about this wide for OCR


def load(path: Path) -> Img:
    """Load and apply the camera's EXIF rotation (phones often store photos sideways)."""
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        arr = np.asarray(im)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def _resize(img: Img) -> Img:
    h, w = img.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale >= 1:
        return img
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def _order(pts: NDArray[np.float32]) -> NDArray[np.float32]:
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array(
        [pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]],
        dtype=np.float32,
    )


def _crop_page(img: Img) -> tuple[Img, bool]:
    """Find the paper's outline and flatten it. Skipped unless a large 4-corner shape is found."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = img.shape[0] * img.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) == 4 and cv2.contourArea(approx) > 0.35 * area:
            src = _order(approx.reshape(4, 2).astype(np.float32))
            w = int(max(np.linalg.norm(src[2] - src[3]), np.linalg.norm(src[1] - src[0])))
            h = int(max(np.linalg.norm(src[1] - src[2]), np.linalg.norm(src[0] - src[3])))
            dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
            m = cv2.getPerspectiveTransform(src, dst)
            return cv2.warpPerspective(img, m, (w, h)), True
    return img, False


def _crop_paper_colour(img: Img) -> tuple[Img, bool]:
    """Fallback: the invoice is the largest bright, low-saturation region of the photo."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 1] < 70) & (hsv[..., 2] > 135)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((31, 31), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return img, False
    c = max(contours, key=cv2.contourArea)
    area = img.shape[0] * img.shape[1]
    if not 0.3 * area < cv2.contourArea(c) < 0.97 * area:
        return img, False
    x, y, w, h = cv2.boundingRect(c)
    return img[y : y + h, x : x + w], True


def _deskew(gray: Img) -> tuple[Img, float]:
    """Rotate small tilts (|angle| <= 10 degrees) using the dominant text-line angle."""
    inv = cv2.bitwise_not(gray)
    thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    lines = cv2.HoughLinesP(
        thresh, 1, np.pi / 720, threshold=200, minLineLength=gray.shape[1] // 4, maxLineGap=20
    )
    if lines is None:
        return gray, 0.0
    angles = [np.degrees(np.arctan2(y2 - y1, x2 - x1)) for x1, y1, x2, y2 in lines.reshape(-1, 4)]
    angles = [a for a in angles if abs(a) <= 10]
    if not angles:
        return gray, 0.0
    angle = float(np.median(angles))
    if abs(angle) < 0.3:
        return gray, 0.0
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255), angle


_ROTATE = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def _mean_conf(gray: Img) -> float:
    """Mean word confidence of a full-size OCR pass (shrinking hides small print)."""
    data = pytesseract.image_to_data(
        gray, lang="eng", config="--oem 1 --psm 6", output_type=pytesseract.Output.DICT
    )
    confs = [
        float(c)
        for t, c in zip(data["text"], data["conf"], strict=True)
        if t.strip() and float(c) > 0
    ]
    return sum(confs) / len(confs) if confs else 0.0


def _orient(gray: Img) -> tuple[Img, int]:
    """Tesseract OSD suggests a rotation. Accept it when OSD is confident; otherwise keep it only
    if OCR reads clearly better that way (spike: upside-down photo 38 -> 60 mean confidence)."""
    try:
        osd = pytesseract.image_to_osd(gray, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        return gray, 0
    suggested = int(osd["rotate"])
    if suggested not in _ROTATE:
        return gray, 0
    rotated = cv2.rotate(gray, _ROTATE[suggested])
    if float(osd["orientation_conf"]) >= 2.0 or _mean_conf(rotated) > _mean_conf(gray) + 5:
        return rotated, suggested
    return gray, 0


def clean(path: Path) -> tuple[Img, dict[str, object]]:
    """Returns the cleaned grayscale image and what was done (for the benchmark report)."""
    img = _resize(load(path))
    img, cropped = _crop_page(img)
    crop_method = "edges" if cropped else None
    if not cropped:
        img, cropped = _crop_paper_colour(img)
        crop_method = "paper-colour" if cropped else None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray, rotated = _orient(gray)
    gray, angle = _deskew(gray)
    scale = OCR_WIDTH / gray.shape[1]
    if scale > 1.05:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return gray, {
        "crop": crop_method,
        "rotated": rotated,
        "deskew_deg": round(angle, 2),
        "upscale": round(scale, 2) if scale > 1.05 else 1.0,
        "size": list(gray.shape),
    }
