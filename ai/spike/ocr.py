"""OCR engines behind one interface (REQ-IVP-03): words with positions and confidence.

- "rapid": RapidOCR = PP-OCRv4 (PaddleOCR) models on ONNX Runtime. Returns whole text lines.
- "tesseract": Tesseract 5 (LSTM). Returns real word boxes with spaces kept.

`layout_text()` renders rows with column gaps so a text-only LLM can read the invoice table.
"""

import shutil
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Literal

import numpy as np
import pytesseract
from numpy.typing import NDArray
from rapidocr_onnxruntime import RapidOCR

Engine = Literal["rapid", "tesseract"]
_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


@dataclass(frozen=True)
class Word:
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    line: tuple[int, int, int] | None = None  # Tesseract (block, paragraph, line) id

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return self.y1 - self.y0


@lru_cache
def _engine() -> RapidOCR:
    return RapidOCR()


def read(image: NDArray[np.uint8], engine: Engine = "rapid") -> list[Word]:
    return _read_tesseract(image) if engine == "tesseract" else _read_rapid(image)


def _read_rapid(image: NDArray[np.uint8]) -> list[Word]:
    result, _ = _engine()(image)
    words = []
    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        words.append(Word(str(text), float(score), min(xs), min(ys), max(xs), max(ys)))
    return words


def _tesseract_cmd() -> str:
    found = shutil.which("tesseract")
    if found:
        return found
    if _WINDOWS_TESSERACT.exists():
        return str(_WINDOWS_TESSERACT)
    raise RuntimeError("Tesseract not found. Install it (winget install UB-Mannheim.TesseractOCR).")


def _read_tesseract(image: NDArray[np.uint8]) -> list[Word]:
    pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd()
    # psm 6: one uniform block of text, which suits invoice tables best in our tests.
    data = pytesseract.image_to_data(
        image, lang="eng", config="--oem 1 --psm 6", output_type=pytesseract.Output.DICT
    )
    words = []
    for i, text in enumerate(data["text"]):
        if text.strip() and float(data["conf"][i]) >= 0:
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            words.append(Word(text.strip(), float(data["conf"][i]) / 100, x, y, x + w, y + h, key))
    return words


def _join_split_rows(pieces: list[list[Word]]) -> list[list[Word]]:
    """Tesseract sometimes splits one table row into two lines at a big gap or a handwritten
    tick. Join pieces whose vertical bands overlap by >= 50% of the smaller piece's height and
    that do not overlap horizontally (they are left and right parts of the same row)."""

    def band(r: list[Word]) -> tuple[float, float]:
        return float(np.median([w.y0 for w in r])), float(np.median([w.y1 for w in r]))

    def span(r: list[Word]) -> tuple[float, float]:
        return min(w.x0 for w in r), max(w.x1 for w in r)

    rows: list[list[Word]] = []
    for piece in pieces:
        for row in rows[-3:]:  # only nearby rows can be the other half
            (a0, a1), (b0, b1) = band(row), band(piece)
            overlap = min(a1, b1) - max(a0, b0)
            (c0, c1), (d0, d1) = span(row), span(piece)
            if overlap >= 0.5 * min(a1 - a0, b1 - b0) and (d0 >= c1 or d1 <= c0):
                row.extend(piece)
                break
        else:
            rows.append(list(piece))
    return rows


def layout_text(words: list[Word]) -> str:
    """Group words into rows by vertical position; separate wide gaps with ' | '."""
    if not words:
        return ""
    median_h = float(np.median([w.h for w in words])) or 10.0
    rows: list[list[Word]]
    if all(w.line is not None for w in words):
        # Tesseract already knows which words share a text line; trust it.
        grouped: dict[tuple[int, int, int] | None, list[Word]] = {}
        for w in words:
            grouped.setdefault(w.line, []).append(w)
        pieces = sorted(grouped.values(), key=lambda r: float(np.median([w.cy for w in r])))
        rows = _join_split_rows(pieces)
    else:
        # Fallback for engines without line ids: compare with the row's mean height, not the
        # last word (chaining the last word merged whole tables on curved paper).
        rows = []
        for w in sorted(words, key=lambda w: w.cy):
            if rows and abs(float(np.mean([x.cy for x in rows[-1]])) - w.cy) < median_h * 0.5:
                rows[-1].append(w)
            else:
                rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: w.x0)
        parts = [row[0].text]
        for prev, cur in pairwise(row):
            gap = cur.x0 - prev.x1
            parts.append(" | " if gap > median_h * 1.5 else " ")
            parts.append(cur.text)
        out.append("".join(parts))
    return "\n".join(out)


def mean_confidence(words: list[Word]) -> float:
    return float(np.mean([w.score for w in words])) if words else 0.0
