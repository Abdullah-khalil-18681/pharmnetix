"""OCR adapter (REQ-IVP-03, SRS 2.5 "replaceable engines").

Modules depend on the `OcrEngine` protocol, never on a concrete engine. ADR-007 chose Tesseract 5
after the PNX-010 spike; the 30 Nov 2026 addendum adds RapidOCR (PP-OCRv4 on ONNX Runtime), which
reads bent and angled phone photos far better (15 vs 4-7 complete rows on a curved page).
`BestOf` runs both on the same cleaned page and keeps whichever text yields more invoice rows.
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
    # RapidOCR: the detected text segment this word belongs to, and that segment's left/right
    # edge mid-heights, so a row can be followed across a slanted or curved page.
    seg: int | None = None
    seg_yl: float = 0.0
    seg_yr: float = 0.0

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


class RapidEngine:
    """PP-OCRv4 detection + recognition on ONNX Runtime (CPU, offline). It returns text
    segments with a box per character; words are split where characters stop touching, so a
    quantity printed next to a batch ("1 AAA076") is not read as one token."""

    name = "rapidocr"

    def __init__(self) -> None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as e:  # pragma: no cover - depends on the server image
            raise OcrUnavailableError("RapidOCR is not installed on the server.") from e
        self._ocr = RapidOCR()

    def read(self, image: Img) -> list[Word]:
        result, _ = self._ocr(image, return_word_box=True)
        words: list[Word] = []
        for seg, item in enumerate(result or []):
            box, text, score = item[0], str(item[1]), float(item[2])
            yl = (box[0][1] + box[3][1]) / 2
            yr = (box[1][1] + box[2][1]) / 2
            chars = item[4] if len(item) > 4 else []
            char_boxes = item[3] if len(item) > 3 else []
            if not chars or len(chars) != len(char_boxes):
                xs, ys = [p[0] for p in box], [p[1] for p in box]
                words.append(
                    Word(text, score, min(xs), min(ys), max(xs), max(ys), None, seg, yl, yr)
                )
                continue
            words += _split_words(chars, char_boxes, score, seg, yl, yr)
        return words

    def orientation(self, image: Img) -> tuple[int, float] | None:
        return None  # page orientation comes from Tesseract during clean-up


def _split_words(
    chars: list[str], boxes: list[Any], score: float, seg: int, yl: float, yr: float
) -> list[Word]:
    spans = [
        (min(p[0] for p in b), max(p[0] for p in b), min(p[1] for p in b), max(p[1] for p in b))
        for b in boxes
    ]
    widths = [s[1] - s[0] for s, c in zip(spans, chars, strict=True) if c.strip()]
    gap_limit = (float(np.median(widths)) if widths else 10.0) * 0.6
    words: list[Word] = []
    current: list[int] = []

    def flush() -> None:
        if current:
            sp = [spans[i] for i in current]
            text = "".join(chars[i] for i in current)
            words.append(
                Word(text, score, min(s[0] for s in sp), min(s[2] for s in sp),
                     max(s[1] for s in sp), max(s[3] for s in sp), None, seg, yl, yr)
            )  # fmt: skip
            current.clear()

    for i, c in enumerate(chars):
        if not c.strip():
            flush()
            continue
        if current and spans[i][0] - spans[current[-1]][1] > gap_limit:
            flush()
        current.append(i)
    flush()
    return words


class BestOf:
    """Several engines on the same cleaned page; the caller keeps the best reading.
    The first engine also does orientation during clean-up."""

    def __init__(self, engines: list[OcrEngine]) -> None:
        self.engines = engines
        self.name = "+".join(e.name for e in engines)

    def read(self, image: Img) -> list[Word]:
        return self.engines[0].read(image)

    def orientation(self, image: Img) -> tuple[int, float] | None:
        return self.engines[0].orientation(image)


@lru_cache
def get_engine(cmd: str | None = None) -> OcrEngine:
    tesseract = TesseractEngine(cmd)
    try:
        return BestOf([tesseract, RapidEngine()])
    except OcrUnavailableError:
        return tesseract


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


def _chain_segments(words: list[Word], median_h: float) -> list[list[Word]]:
    """Join text segments into table rows from left to right. Each segment predicts where its
    row continues (its own slope), so rows stay together on bent or angled paper."""
    segments: dict[int, list[Word]] = {}
    for w in words:
        segments.setdefault(w.seg or 0, []).append(w)
    rows: list[list[list[Word]]] = []
    for seg in sorted(segments.values(), key=lambda s: min(w.x0 for w in s)):
        x0 = min(w.x0 for w in seg)
        best: list[list[Word]] | None = None
        best_dy = 0.0
        for row in rows:
            last = row[-1]
            lx0, lx1 = min(w.x0 for w in last), max(w.x1 for w in last)
            if x0 < lx1 - median_h * 0.5:
                continue
            slope = (last[0].seg_yr - last[0].seg_yl) / max(lx1 - lx0, 1.0)
            predicted = last[0].seg_yr + slope * (x0 - lx1)
            dy = abs(seg[0].seg_yl - predicted)
            if dy <= median_h * 0.6 and (best is None or dy < best_dy):
                best, best_dy = row, dy
        if best is None:
            rows.append([seg])
        else:
            best.append(seg)
    rows.sort(key=lambda r: r[0][0].seg_yl)
    return [[w for seg in row for w in seg] for row in rows]


def layout_text(words: list[Word]) -> str:
    """Rows in reading order; ' | ' marks a wide column gap. Uses the engine's line ids when
    available (spike: grouping by y alone merged 7 rows into one on curved paper)."""
    if not words:
        return ""
    median_h = float(np.median([w.h for w in words])) or 10.0
    if all(w.seg is not None for w in words):
        rows = _chain_segments(words, median_h)
    elif all(w.line is not None for w in words):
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
