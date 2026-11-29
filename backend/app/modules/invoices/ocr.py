"""OCR adapter (REQ-IVP-03, SRS 2.5 "replaceable engines").

Modules depend on the `OcrEngine` protocol, never on Tesseract directly. ADR-007 chose Tesseract 5
after the PNX-010 spike (word boxes and line ids kept; 0.4 s vs 4.6 s for PP-OCR on a page).
"""

import shutil
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pytesseract
from numpy.typing import NDArray

Img = NDArray[Any]  # OpenCV arrays (uint8 images in practice)
_WINDOWS_DEFAULT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


class OcrUnavailableError(RuntimeError):
    """The OCR engine is not installed or not running; staff can still enter the invoice."""


@dataclass(frozen=True)
class Word:
    text: str
    score: float
    x0: float
    y0: float
    x1: float
    y1: float
    line: tuple[int, int, int] | None = None

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> float:
        return self.y1 - self.y0


class OcrEngine(Protocol):
    name: str

    def read(self, image: Img) -> list[Word]: ...

    def orientation(self, image: Img) -> tuple[int, float] | None:
        """(clockwise degrees to rotate: 0/90/180/270, confidence) or None if unknown."""
        ...


class TesseractEngine:
    name = "tesseract"

    def __init__(self, cmd: str | None = None) -> None:
        found = cmd or shutil.which("tesseract")
        if not found and _WINDOWS_DEFAULT.exists():
            found = str(_WINDOWS_DEFAULT)
        if not found:
            raise OcrUnavailableError("Tesseract OCR is not installed on the server.")
        self.cmd = found

    def _run(self) -> None:
        pytesseract.pytesseract.tesseract_cmd = self.cmd

    def read(self, image: Img) -> list[Word]:
        self._run()
        try:
            data = pytesseract.image_to_data(
                image, lang="eng", config="--oem 1 --psm 6", output_type=pytesseract.Output.DICT
            )
        except (pytesseract.TesseractNotFoundError, OSError) as e:
            raise OcrUnavailableError(str(e)) from e
        words = []
        for i, text in enumerate(data["text"]):
            if text.strip() and float(data["conf"][i]) >= 0:
                x, y = data["left"][i], data["top"][i]
                w, h = data["width"][i], data["height"][i]
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                words.append(
                    Word(text.strip(), float(data["conf"][i]) / 100, x, y, x + w, y + h, key)
                )
        return words

    def orientation(self, image: Img) -> tuple[int, float] | None:
        self._run()
        try:
            osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT)
        except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, OSError):
            return None
        return int(osd["rotate"]), float(osd["orientation_conf"])


@lru_cache
def get_engine(cmd: str | None = None) -> OcrEngine:
    return TesseractEngine(cmd)


def mean_confidence(words: list[Word]) -> float:
    return float(np.mean([w.score for w in words])) if words else 0.0


def _join_split_rows(pieces: list[list[Word]]) -> list[list[Word]]:
    """Tesseract sometimes splits one table row in two at a wide gap or a handwritten tick:
    join pieces whose vertical bands overlap and which sit side by side."""

    def band(r: list[Word]) -> tuple[float, float]:
        return float(np.median([w.y0 for w in r])), float(np.median([w.y1 for w in r]))

    def span(r: list[Word]) -> tuple[float, float]:
        return min(w.x0 for w in r), max(w.x1 for w in r)

    rows: list[list[Word]] = []
    for piece in pieces:
        for row in rows[-3:]:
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
    """Rows in reading order; ' | ' marks a wide column gap. Uses the engine's line ids when
    available (spike: grouping by y alone merged 7 rows into one on curved paper)."""
    if not words:
        return ""
    median_h = float(np.median([w.h for w in words])) or 10.0
    if all(w.line is not None for w in words):
        grouped: dict[tuple[int, int, int] | None, list[Word]] = {}
        for w in words:
            grouped.setdefault(w.line, []).append(w)
        pieces = sorted(grouped.values(), key=lambda r: float(np.median([w.cy for w in r])))
        rows = _join_split_rows(pieces)
    else:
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
            parts.append(" | " if cur.x0 - prev.x1 > median_h * 1.5 else " ")
            parts.append(cur.text)
        out.append("".join(parts))
    return "\n".join(out)
