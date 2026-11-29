"""Rule-based extraction from OCR layout text (ADR-007 Route C). No LLM, nothing invented.

Lines are found by a batch+expiry pattern. Quantity, rate and amount are the three numbers in
the row where quantity x rate ~= amount, which locates the columns on any supplier's layout and
doubles as the REQ-IVP-07 sanity check. Anything doubtful is flagged for the pharmacist.
"""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import permutations

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_MON = "|".join(MONTHS)

# 262144 /6-28 | 265P316/8-31 | 1225345 /11-28 | 264D020 Apr-2028 | 4A722 9-28 | AB12 03/2027
BATCH_EXPIRY = re.compile(
    # A space or slash MUST separate batch and expiry, so a price like 1645.28 is never split
    # into batch "164" + expiry "5.28".
    rf"(?P<batch>\b[A-Z0-9][A-Z0-9-]{{2,14}})(?:\s*[/|\\]\s*|\s+)"
    rf"(?P<exp>(?:{_MON})[-/ ]?\d{{2,4}}|\d{{1,2}}[-/.]\d{{2,4}})\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"(?<![\w/])-?\d[\d,]*(?:\.\d+)?(?![\w/%])")

FLAG_EXPIRY_CORRECTED = "expiry_corrected"
FLAG_MATH = "qty_rate_amount_mismatch"
FLAG_EXPIRED = "expired"


@dataclass
class ParsedLine:
    description: str
    batch_no: str
    expiry_text: str
    expiry_date: date | None
    quantity: int | None = None
    rate: Decimal | None = None
    line_total: Decimal | None = None
    flags: list[str] = field(default_factory=list)
    raw: str = ""


@dataclass
class ParsedHeader:
    invoice_number: str | None = None
    invoice_date: date | None = None
    total: Decimal | None = None
    header_text: str = ""


def _year(text: str) -> int | None:
    y = int(text)
    if y < 100:
        y += 2000
    return y if 2015 <= y <= 2045 else None


def parse_expiry(text: str) -> tuple[date | None, str, bool]:
    """Expiry as printed -> last day of that month. Returns (date, normalised text, corrected).

    The slash before a month is often read as 1 or 7 ('/6-28' -> '16-28'): a month above 12
    that starts with 1 or 7 is corrected and flagged.
    """
    t = text.strip().upper()
    corrected = False
    m = re.fullmatch(rf"({_MON})[-/ ]?(\d{{2,4}})", t)
    if m:
        month, year = MONTHS.index(m[1]) + 1, _year(m[2])
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{2,4})", t)
        if not m:
            return None, text, False
        month, year = int(m[1]), _year(m[2])
        if month > 12 and m[1][0] in "17" and 1 <= int(m[1][1:]) <= 12:
            month, corrected = int(m[1][1:]), True
    if year is None or not 1 <= month <= 12:
        return None, text, False
    last = calendar.monthrange(year, month)[1]
    return date(year, month, last), f"{month:02d}/{year}", corrected


def _money(token: str) -> Decimal | None:
    try:
        return Decimal(token.replace(",", ""))
    except InvalidOperation:
        return None


def parse_line(line: str, today: date) -> ParsedLine | None:
    match = None
    for candidate in BATCH_EXPIRY.finditer(line):
        batch = candidate["batch"]
        if not any(c.isdigit() for c in batch):
            continue
        expiry, _, _ = parse_expiry(candidate["exp"])
        if expiry is not None:
            match = candidate
            break
    if match is None:
        return None
    left = line[: match.start()]
    if not re.search(r"[A-Za-z]{3,}", left):
        return None

    parts = [p.strip(" *|$") for p in left.split("|")]
    description = max(parts, key=lambda p: sum(c.isalpha() for c in p), default="")
    description = re.sub(r"^[\d\W]+\s+(?=[*A-Za-z])", "", description).strip(" *")
    expiry_date, expiry_text, corrected = parse_expiry(match["exp"])
    parsed = ParsedLine(
        description=description[:300],
        batch_no=match["batch"].upper(),
        expiry_text=expiry_text,
        expiry_date=expiry_date,
        raw=line,
    )
    if corrected:
        parsed.flags.append(FLAG_EXPIRY_CORRECTED)
    if expiry_date and expiry_date <= today:
        parsed.flags.append(FLAG_EXPIRED)

    rest = line[: match.start()] + " " + line[match.end() :]
    tokens = [(t, _money(t)) for t in NUMBER.findall(rest)]
    values = [(t, v) for t, v in tokens if v is not None and v > 0]
    best: tuple[int, Decimal, Decimal, Decimal] | None = None
    for (qt, q), (rt, r), (_, a) in permutations(values, 3):
        if q != q.to_integral_value() or not 0 < q <= 10_000:
            continue
        if abs(q * r - a) > max(Decimal(1), a * Decimal("0.01")):
            continue
        # Prefer a whole-number quantity token and a rate printed with decimals.
        score = (int("." not in qt) + int("." in rt), a)
        if best is None or score > (best[0], best[3]):
            best = (score[0], q, r, a)
    if best:
        parsed.quantity, parsed.rate, parsed.line_total = int(best[1]), best[2], best[3]
    else:
        parsed.flags.append(FLAG_MATH)
    return parsed


def parse_lines(text: str, today: date) -> list[ParsedLine]:
    return [p for p in (parse_line(line, today) for line in text.splitlines()) if p]


_INVOICE_NO = [
    re.compile(
        # "Invoice # | 0761941": OCR marks the column gap as " | ", so allow it as a separator.
        r"(?:invoice|inv|cash\s*memo|memo|bill)\s*(?:no|#|number)?[\s:.#|]*([A-Z0-9][A-Z0-9/-]{3,20})",
        re.I,
    ),
    re.compile(r"\bNo\s*[:.][\s|]*([A-Z0-9][A-Z0-9/-]{3,20})", re.I),
]
_DATE = re.compile(rf"\b(\d{{1,2}})[-/.](\d{{1,2}}|{_MON})[-/.](\d{{2,4}})\b", re.I)
_TOTAL_KEYS = ("net payable", "net total", "grand total", "net amount", "total payable", "total")


def _date(m: re.Match[str]) -> date | None:
    day, mon, year = int(m[1]), m[2].upper(), _year(m[3])
    month = MONTHS.index(mon) + 1 if mon in MONTHS else int(mon)
    if year is None or not 1 <= month <= 12:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_header(text: str) -> ParsedHeader:
    lines = text.splitlines()
    header = ParsedHeader(header_text="\n".join(lines[:12]))
    for pattern in _INVOICE_NO:
        found = next(
            (
                m[1]
                for line in lines[:30]
                for m in pattern.finditer(line)
                if any(c.isdigit() for c in m[1])
            ),
            None,
        )
        if found:
            header.invoice_number = found.strip("/-")
            break
    dated = [line for line in lines[:40] if "date" in line.lower()] + lines[:40]
    for line in dated:
        m = _DATE.search(line)
        if m and (d := _date(m)):
            header.invoice_date = d
            break
    for key in _TOTAL_KEYS:
        hits = [line for line in lines if key in line.lower()]
        for line in reversed(hits):
            after_key = re.split(re.escape(key), line, flags=re.IGNORECASE)[-1]
            numbers = [_money(t) for t in NUMBER.findall(after_key)]
            numbers = [n for n in numbers if n is not None and n > 0]
            if numbers:
                header.total = numbers[-1]
                break
        if header.total is not None:
            break
    return header
