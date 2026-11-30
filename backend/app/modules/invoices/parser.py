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

_JUNK = "[\"'`‘’“”°§~«»*—–]"  # noqa: RUF001 (real OCR marks)

# 262144 /6-28 | 265P316/8-31 | 1225345 /11-28 | 264D020 Apr-2028 | 4A722 9-28 | AB12 03/2027
# 5FH081 01/04/2029 (full day/month/year, e.g. Al Qamar)
BATCH_EXPIRY = re.compile(
    # A space or slash MUST separate batch and expiry, so a price like 1645.28 is never split
    # into batch "164" + expiry "5.28". Full dates are tried first so "01/04/2029" is not
    # cut to "01/04".
    # OCR often glues stray marks to either side of the gap (“2RU209° 01/11/2027, 4RU179 “01/09,
    # EY044~—«01/07/2028): they count as the gap, but a digit or dot never does.
    rf"(?P<batch>\b[A-Z0-9][A-Z0-9-]{{2,14}})(?:{_JUNK}*(?:\s*[/|\\]\s*|\s+)|{_JUNK}+)"
    rf"(?:{_JUNK}+\s*)?"
    rf"(?P<exp>\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|(?:{_MON})[-/ ]?\d{{2,4}}|\d{{1,2}}[-/.]\d{{2,4}})\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"(?<![\w/])-?\d[\d,]*(?:\.\d+)?(?![\w/%])")

FLAG_EXPIRY_CORRECTED = "expiry_corrected"
FLAG_MATH = "qty_rate_amount_mismatch"
FLAG_EXPIRED = "expired"
FLAG_QTY_INFERRED = "qty_inferred"
FLAG_NO_BATCH = "no_batch_printed"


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
    full = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t)
    if full:
        # Day/month/year. "01/08/2029" is how many distributors print "August 2029", so day 1
        # means the whole month; any other valid day is kept as printed.
        day, month, year = int(full[1]), int(full[2]), _year(full[3])
        if year is None or not 1 <= month <= 12:
            return None, text, False
        last = calendar.monthrange(year, month)[1]
        if day == 1 or not 1 <= day <= last:
            day = last
        return date(year, month, day), f"{month:02d}/{year}", False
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
    # "595,00" / "1173,85": a comma before exactly two final digits is a decimal comma
    # (common in OCR of dot-matrix prints); otherwise commas group thousands ("1,161.78").
    if re.fullmatch(r"\d+,\d{2}", token):
        token = token.replace(",", ".")
    try:
        return Decimal(token.replace(",", ""))
    except InvalidOperation:
        return None


def _has_decimals(token: str) -> bool:
    return bool(re.search(r"[.,]\d{2}$", token))


def _within(expected: Decimal, amount: Decimal) -> Decimal | None:
    """The error if `amount` is `expected` give or take 1% (rounded or small tax), else None.
    Never more than a few paisa off on small amounts: 1 x 2.20 is not "3"."""
    error = abs(expected - amount)
    return error if error <= max(Decimal("0.05"), amount * Decimal("0.01")) else None


def _amounts(text: str) -> tuple[int, Decimal, Decimal, bool] | None:
    """(quantity, rate, line total, quantity_was_worked_out) from the numbers on a row."""
    # Money has at most 2 decimals: "9619.0030" is a tariff code, not a price.
    tokens = [(t, _money(t)) for t in NUMBER.findall(text) if not re.search(r"\.\d{3,}$", t)]
    values = [(i, t, v) for i, (t, v) in enumerate(tokens) if v is not None and v > 0]
    best: tuple[tuple[int, Decimal, Decimal], int, Decimal, Decimal] | None = None
    for (_, qt, q), (ri, rt, r), (ai, _, a) in permutations(values, 3):
        if q != q.to_integral_value() or not 0 < q <= 10_000:
            continue
        if ai < ri:  # the amount column always comes after the rate
            continue
        error = _within(q * r, a)
        if error is None:
            continue
        # Prefer a whole-number quantity and a rate printed with decimals, then the closest
        # match (289.00 x 1 = 289.00 beats 290.44 with tax), then the larger amount.
        score = (int("." not in qt) + int(_has_decimals(rt)), -error / a, a)
        if best is None or score > best[0]:
            best = (score, int(q), r, a)
    if best:
        return best[1], best[2], best[3], False

    # The quantity is often unreadable: staff tick or circle it on the paper. If the amount is
    # a whole multiple of a rate printed with decimals (1785 = 3 x 595.00), that multiple is
    # the quantity. Flagged so the reviewer confirms it.
    inferred: tuple[tuple[int, Decimal], int, Decimal, Decimal] | None = None
    for (ri, rt, r), (ai, at, a) in permutations(values, 2):
        if ai < ri or not _has_decimals(rt) or r < 1 or a < r:
            continue
        # "408.00 ... 40800" is the same number with the point lost, not 100 x 408.
        if rt != at and re.sub(r"\D", "", rt) == re.sub(r"\D", "", at):
            continue
        n = int((a / r).to_integral_value())
        if not 1 <= n <= 100:
            continue
        # Without a printed quantity, only accept whole-rupee rounding (484.50 -> 485).
        error = abs(n * r - a)
        if error > max(Decimal("0.05"), min(a * Decimal("0.01"), Decimal(1))):
            continue
        # The smallest quantity wins (a guess of 1 x 329.18 beats 24 x 13.72), then the
        # closest match.
        rank = (-n, -error / a)
        if inferred is None or rank > inferred[0]:
            inferred = (rank, n, r, a)
    if inferred:
        return inferred[1], inferred[2], inferred[3], True
    return None


def _description(left: str) -> str:
    parts = [p.strip(" *|$") for p in left.split("|")]
    description = max(parts, key=lambda p: sum(c.isalpha() for c in p), default="")
    # Premier marks every product with "*": anything before it is the row number and code
    # ("1S 36017 * KESTINE 10MG" -> "KESTINE 10MG").
    description = re.sub(r"^[^*]{0,14}\*\s*(?=[A-Za-z])", "", description)
    description = re.sub(r"^[\d\W]+\s+(?=[*A-Za-z])", "", description).strip(" *")
    # Row number + distributor item code: "1 420/MOVCOL", "S OOS/RULING" (OCR reads 0 as O/S).
    description = re.sub(r"^(?:\S{1,2}\s+)?[0-9OoSIl]{2,4}/(?=[A-Za-z])", "", description)
    # Barcodes, tariff codes and the numbers after them ("L48 x 2 8964003018412 9619.0030 48").
    description = re.sub(r"\s+(?:\d{8,}|\d+\.\d{3,})\b.*$", "", description)
    return description.strip()[:300]


# Rows that carry money but are not products (only checked for rows without a batch).
_NOT_A_PRODUCT = re.compile(
    r"\b(?:total|sub\s*total|amount|tax|gst|discount|disc|gross|net|balance|payable|grand|"
    r"invoice|promo\w*|advance|round\w*|freight|carriage|previous|received|cash|credit|"
    # Legal text under the table: "FORM-5 [see rule 6(2)(i) ...] Warranty under section 23".
    r"pass\s*on|rules?|section|warranty|form\s*-?\s*\d+)\b",
    re.I,
)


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
        return _parse_unbatched(line)
    left = line[: match.start()]
    if not re.search(r"[A-Za-z]{3,}", left):
        return None

    expiry_date, expiry_text, corrected = parse_expiry(match["exp"])
    parsed = ParsedLine(
        description=_description(left),
        batch_no=match["batch"].upper(),
        expiry_text=expiry_text,
        expiry_date=expiry_date,
        raw=line,
    )
    if corrected:
        parsed.flags.append(FLAG_EXPIRY_CORRECTED)
    if expiry_date and expiry_date <= today:
        parsed.flags.append(FLAG_EXPIRED)
    _set_amounts(parsed, line[: match.start()] + " " + line[match.end() :])
    return parsed


def _parse_unbatched(line: str) -> ParsedLine | None:
    """Invoices that print no batch or expiry (Butterfly, FMCG distributors such as Friend
    Trader): a row is a product if it has a name and numbers that work out as qty x rate =
    amount. Batch and expiry are then typed from the pack at review; confirm requires them."""
    if _NOT_A_PRODUCT.search(line):
        return None
    if not re.search(r"[A-Za-z]{3,}", line):
        return None
    amounts = _amounts(line)
    if amounts is None:
        return None
    description = _description(line)
    if sum(c.isalpha() for c in description) < 3:
        return None
    parsed = ParsedLine(
        description=description, batch_no="", expiry_text="", expiry_date=None, raw=line
    )
    parsed.flags.append(FLAG_NO_BATCH)
    _apply(parsed, amounts)
    return parsed


def _set_amounts(parsed: ParsedLine, text: str) -> None:
    amounts = _amounts(text)
    if amounts is None:
        parsed.flags.append(FLAG_MATH)
    else:
        _apply(parsed, amounts)


def _apply(parsed: ParsedLine, amounts: tuple[int, Decimal, Decimal, bool]) -> None:
    parsed.quantity, parsed.rate, parsed.line_total, inferred = amounts
    if inferred:
        parsed.flags.append(FLAG_QTY_INFERRED)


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
