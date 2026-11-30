"""OCR layout and engine choice (ADR-007 addendum, 30 Nov 2026)."""

import io

import numpy as np
from PIL import Image

from app.modules.invoices import ocr
from app.modules.invoices.ocr import BestOf, Word, layout_text
from app.modules.invoices.service import ocr_pages


def _box(x0: float, x1: float, y0: float = 0, y1: float = 30) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def test_characters_are_split_into_words_at_real_gaps() -> None:
    # RapidOCR read "1AAA076 APR-30" as one string; the boxes show a gap after the "1".
    chars = ["1", "A", "A", "A", "0", "7", "6", " ", "A", "P", "R"]
    xs = [0, 27, 41, 55, 69, 83, 97, 111, 120, 134, 148]
    boxes = [_box(x, x + 13) for x in xs]
    words = ocr._split_words(chars, boxes, 0.9, seg=0, yl=15, yr=15)
    assert [w.text for w in words] == ["1", "AAA076", "APR"]


def _seg(text: str, seg: int, x0: float, x1: float, yl: float, yr: float) -> Word:
    return Word(text, 0.9, x0, min(yl, yr) - 12, x1, max(yl, yr) + 12, None, seg, yl, yr)


def test_rows_are_followed_across_a_slanted_page() -> None:
    # Two table rows tilted downwards to the right (bent paper): the right-hand amounts sit
    # lower than the next row's name starts, so grouping by height alone would mix them.
    words = [
        _seg("ROVISTA TAB 10MG", 0, 0, 600, 100, 112),
        _seg("1 F06088 MAY-29", 1, 700, 1000, 114, 120),
        _seg("1,156", 2, 1100, 1250, 122, 125),
        _seg("ROVISTA 5MG", 3, 0, 500, 150, 160),
        _seg("1 F05049 MAY-29", 4, 700, 1000, 164, 170),
        _seg("697", 5, 1100, 1200, 172, 175),
    ]
    assert layout_text(words).splitlines() == [
        "ROVISTA TAB 10MG | 1 F06088 MAY-29 | 1,156",
        "ROVISTA 5MG | 1 F05049 MAY-29 | 697",
    ]


class _Engine:
    def __init__(self, name: str, rows: list[str]) -> None:
        self.name = name
        self.rows = rows

    def read(self, image: object) -> list[Word]:
        return [
            Word(t, 0.9, 0, i * 40, 900, i * 40 + 30, (1, 1, i)) for i, t in enumerate(self.rows)
        ]

    def orientation(self, image: object) -> tuple[int, float] | None:
        return None


def _png() -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((400, 300, 3), 255, np.uint8)).save(buf, "PNG")
    return buf.getvalue()


def test_best_of_keeps_the_reading_with_more_invoice_rows() -> None:
    weak = _Engine("weak", ["ROVISTA TAB 10MG | 1 F06088 MAY-29 | 1156 | 1156", "garbled ~~ row"])
    strong = _Engine(
        "strong",
        [
            "ROVISTA TAB 10MG | 1 F06088 MAY-29 | 1156.00 | 1156.00",
            "ROVISTA 5MG 3X10S | 1 F05049 MAY-29 | 697.00 | 697.00",
        ],
    )
    [page] = ocr_pages([_png()], BestOf([weak, strong]))  # type: ignore[list-item]
    assert page.preprocess["engine"] == "strong"
    assert page.preprocess["scores"] == {"weak": [1, 1], "strong": [2, 2]}
    assert "F05049" in page.text


def test_a_failing_engine_is_skipped() -> None:
    class Broken(_Engine):
        def read(self, image: object) -> list[Word]:
            raise RuntimeError("model crashed")

    good = _Engine("good", ["ROVISTA 5MG 3X10S | 1 F05049 MAY-29 | 697.00 | 697.00"])
    [page] = ocr_pages([_png()], BestOf([good, Broken("broken", [])]))  # type: ignore[list-item]
    assert page.preprocess["engine"] == "good"
