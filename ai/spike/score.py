"""Field-level accuracy against a person-checked truth file (SRS 5.4: report at field level).

Header fields and line fields are scored separately. Lines are paired by description similarity,
so a missed or extra line costs only that line.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from spike.schema import InvoiceExtraction, InvoiceLine

HEADER_TEXT = ("supplier_name", "invoice_number", "invoice_date")
HEADER_NUM = ("subtotal", "discount", "tax", "total")
LINE_TEXT = ("batch_no", "expiry")
LINE_NUM = ("quantity", "bonus", "rate", "discount", "tax", "line_total")


def _norm(s: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (s or "").upper())


def _same_num(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 0.51


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


@dataclass
class Score:
    header_correct: int = 0
    header_total: int = 0
    lines_truth: int = 0
    lines_found: int = 0
    lines_extra: int = 0
    line_fields_correct: int = 0
    line_fields_total: int = 0
    per_field: dict[str, list[int]] = field(default_factory=dict)  # name -> [correct, total]

    def _tick(self, name: str, ok: bool) -> None:
        c = self.per_field.setdefault(name, [0, 0])
        c[0] += ok
        c[1] += 1

    def add(self, other: "Score") -> None:
        for f in ("header_correct", "header_total", "lines_truth", "lines_found", "lines_extra",
                  "line_fields_correct", "line_fields_total"):  # fmt: skip
            setattr(self, f, getattr(self, f) + getattr(other, f))
        for k, (c, t) in other.per_field.items():
            mine = self.per_field.setdefault(k, [0, 0])
            mine[0] += c
            mine[1] += t

    def pct(self, a: int, b: int) -> str:
        return f"{100 * a / b:.0f}%" if b else "n/a"


def score(pred: InvoiceExtraction, truth: InvoiceExtraction) -> Score:
    s = Score()
    for f in HEADER_TEXT:
        t = getattr(truth, f)
        if t is None:
            continue
        p = getattr(pred, f)
        ok = (_sim(p or "", t) >= 0.85) if f == "supplier_name" else _norm(p) == _norm(t)
        s.header_total += 1
        s.header_correct += ok
        s._tick(f, ok)
    for f in HEADER_NUM:
        t = getattr(truth, f)
        if t is None:
            continue
        ok = _same_num(getattr(pred, f), t)
        s.header_total += 1
        s.header_correct += ok
        s._tick(f, ok)

    unused = list(pred.lines)
    s.lines_truth = len(truth.lines)
    for tl in truth.lines:
        best: InvoiceLine | None = max(
            unused, key=lambda pl: _sim(pl.description, tl.description), default=None
        )
        if best is None or _sim(best.description, tl.description) < 0.6:
            for f in LINE_TEXT + LINE_NUM:
                if getattr(tl, f) is not None:
                    s.line_fields_total += 1
                    s._tick(f"line.{f}", False)
            continue
        unused.remove(best)
        s.lines_found += 1
        for f in LINE_TEXT:
            t = getattr(tl, f)
            if t is None:
                continue
            ok = _norm(getattr(best, f)) == _norm(t)
            s.line_fields_total += 1
            s.line_fields_correct += ok
            s._tick(f"line.{f}", ok)
        for f in LINE_NUM:
            t = getattr(tl, f)
            if t is None:
                continue
            ok = _same_num(getattr(best, f), t)
            s.line_fields_total += 1
            s.line_fields_correct += ok
            s._tick(f"line.{f}", ok)
    s.lines_extra = len(unused)
    return s
