"""Phone-photo clean-up before OCR (REQ-IVP-02). Recipe and numbers from the PNX-010 spike
(ADR-007): mean OCR confidence on 18 real photos rose from 0.37 to 0.54.

- EXIF rotation; page crop by edges, else by paper colour (patterned cloth defeats edges);
- orientation from the OCR engine, verified by reading both ways (7/18 photos were rotated);
- small deskew; upscale to ~2400 px wide in plain grayscale (contrast tricks made OCR worse).
Each step is conservative: when unsure it leaves the image unchanged.
"""

import io
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps

from app.modules.invoices.ocr import OcrEngine, mean_confidence

Img = NDArray[Any]  # OpenCV arrays (uint8 images in practice)
MAX_SIDE = 2200
OCR_WIDTH = 2400
_ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def load(data: bytes) -> Img:
    with Image.open(io.BytesIO(data)) as src:
        arr = np.asarray(ImageOps.exif_transpose(src).convert("RGB"))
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


def _crop_edges(img: Img) -> tuple[Img, bool]:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.dilate(
        cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150), np.ones((3, 3), np.uint8)
    )
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = img.shape[0] * img.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) == 4 and cv2.contourArea(approx) > 0.35 * area:
            src = _order(approx.reshape(4, 2).astype(np.float32))
            w = int(max(np.linalg.norm(src[2] - src[3]), np.linalg.norm(src[1] - src[0])))
            h = int(max(np.linalg.norm(src[1] - src[2]), np.linalg.norm(src[0] - src[3])))
            dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
            return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h)), True
    return img, False


def _crop_paper(img: Img) -> tuple[Img, bool]:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask: Img = ((hsv[..., 1] < 70) & (hsv[..., 2] > 135)).astype(np.uint8) * 255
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


def _orient(gray: Img, engine: OcrEngine) -> tuple[Img, int]:
    found = engine.orientation(gray)
    if not found or found[0] not in _ROTATE:
        return gray, 0
    degrees, confidence = found
    rotated = cv2.rotate(gray, _ROTATE[degrees])
    if confidence >= 2.0:
        return rotated, degrees
    if mean_confidence(engine.read(rotated)) > mean_confidence(engine.read(gray)) + 0.05:
        return rotated, degrees
    return gray, 0


def _deskew(gray: Img) -> tuple[Img, float]:
    inv = cv2.threshold(cv2.bitwise_not(gray), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    lines = cv2.HoughLinesP(
        inv, 1, np.pi / 720, threshold=200, minLineLength=gray.shape[1] // 4, maxLineGap=20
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


def clean(data: bytes, engine: OcrEngine) -> tuple[Img, dict[str, object]]:
    img = _resize(load(data))
    img, cropped = _crop_edges(img)
    method = "edges" if cropped else None
    if not cropped:
        img, cropped = _crop_paper(img)
        method = "paper-colour" if cropped else None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray, rotated = _orient(gray, engine)
    gray, angle = _deskew(gray)
    scale = OCR_WIDTH / gray.shape[1]
    if scale > 1.05:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return gray, {"crop": method, "rotated": rotated, "deskew_deg": round(angle, 2)}
