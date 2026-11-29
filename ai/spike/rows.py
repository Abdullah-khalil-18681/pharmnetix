"""Route C prototype: parse product rows from OCR text with rules, no LLM.

Supplier-agnostic idea: in a product row, find the batch+expiry pair by pattern, and find
(quantity, rate, amount) as the three numbers where quantity x rate ~= amount. The arithmetic
both locates the columns on any layout and sanity-checks the OCR (REQ-IVP-07).
"""

import re
from dataclasses import dataclass, field
from itertools import permutations

MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC"
# 262144 /6-28 | 265P316/8-31 | 1225345 /11-28 | 264D020 Apr-2028 | 4A722 9-28
BATCH_EXPIRY = re.compile(
    rf"(?P<batch>\b[A-Z0-9]{{4,12}})\s*[/|\\]?\s*"
    rf"(?P<exp>(?:{MONTHS})[-/ ]?\d{{2,4}}|\d{{1,2}}[-/.]\d{{2,4}})\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"(?<![\w/])-?\d[\d,]*(?:\.\d+)?(?![\w/%])")


@dataclass
class Row:
    raw: str
    description: str
    batch_no: str | None = None
    expiry: str | None = None
    quantity: float | None = None
    rate: float | None = None
    amount: float | None = None
    flags: list[str] = field(default_factory=list)


def _num(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _fix_expiry(exp: str) -> tuple[str, bool]:
    """'16-28' was '/6-28' (slash read as 1); '77-28' was '/7-28'. Months are 1-12."""
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{2,4})", exp)
    if not m:
        return exp, False
    month, year = int(m[1]), m[2]
    if month > 12 and m[1][0] in "17":
        return f"{int(m[1][1:])}-{year}", True
    return f"{month}-{year}", False


def parse_row(line: str) -> Row | None:
    be = BATCH_EXPIRY.search(line)
    if not be or not re.search(r"[A-Za-z]{3,}", line[: be.start()]):
        return None
    left = line[: be.start()]
    # Description: the longest alphabetic run before the numbers (drops S.No / item codes).
    parts = [p.strip(" *|$") for p in left.split("|")]
    description = max(parts, key=lambda p: sum(c.isalpha() for c in p), default="")
    expiry, fixed = _fix_expiry(be["exp"])
    row = Row(raw=line, description=description, batch_no=be["batch"].upper(), expiry=expiry)
    if fixed:
        row.flags.append("expiry corrected")

    numbers = [n for n in (_num(x) for x in NUMBER.findall(line.replace(be[0], " "))) if n]
    best: tuple[float, float, float] | None = None
    for q, r, a in permutations(numbers, 3):
        consistent = (
            0 < q <= 10_000
            and q == int(q)
            and r > 0
            and a > 0
            and abs(q * r - a) <= max(1.0, 0.01 * a)
        )
        if consistent and (best is None or a > best[2]):
            best = (q, r, a)
    if best:
        row.quantity, row.rate, row.amount = best
    else:
        row.flags.append("qty x rate = amount not found")
    return row


def parse(text: str) -> list[Row]:
    return [r for r in (parse_row(line) for line in text.splitlines()) if r]
