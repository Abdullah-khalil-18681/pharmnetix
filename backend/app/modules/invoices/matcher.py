"""Match invoice lines to catalogue products and the header to a supplier (REQ-IVP-06).

Never guess: the closest catalogue product is proposed with an honest score, and the
reviewer sees the runners-up. How a line is scored (30 Nov 2026, after "FEXOLIS" was matched
to "Fexo" at 80% because the short brand sat inside the longer word):

1. OCR clean-up: digit/letter mix-ups inside words ("CAP0TEN" -> capoten, "25OMG" -> 250mg),
   distributor codes glued to names ("0300025Nicoril").
2. Candidates: pg_trgm similarity between the line's name words and every brand name.
3. Score = how closely the WHOLE brand name equals the name on the line (not "appears inside"),
   adjusted by strength (10 mg vs 20 mg) and dosage form (tablet vs syrup).
4. Below the threshold, or a runner-up almost as good: flagged for the reviewer.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalogue.models import Product
from app.modules.suppliers.models import Supplier

MIN_SCORE = 0.5  # below this nothing is proposed (only suggestions are shown)
AMBIGUOUS_GAP = 0.04  # a runner-up this close means "check"

_UNITS = r"(?:mg|mcg|µg|g|gm|ml|iu|%)"
_STRENGTH = re.compile(rf"\d+(?:\.\d+)?(?:\s*[/+]\s*\d+(?:\.\d+)?)*\s*{_UNITS}", re.I)
_NOISE = {
    "tab", "tabs", "tablet", "tablets", "tb", "cap", "caps", "capsule", "capsules", "syrup",
    "syp", "susp", "suspension", "inj", "injection", "vial", "vials", "amp", "ampoule", "cream",
    "oint", "ointment", "gel", "drops", "drop", "lotion", "sachet", "sachets", "sol", "solution",
    "mg", "ml", "gm", "g", "mcg", "iu", "s", "x", "of", "with", "the", "and", "blister", "pack",
    "box", "strip", "strips", "bottle", "tp", "pcs", "flavour", "flavor",
}  # fmt: skip
_FORMS = {
    "tablet": ("tab", "tabs", "tablet", "tablets", "tb"),
    "capsule": ("cap", "caps", "capsule", "capsules"),
    "syrup": ("syrup", "syp"),
    "suspension": ("susp", "suspension"),
    "injection": ("inj", "injection", "vial", "vials", "amp", "ampoule"),
    "cream": ("cream",),
    "ointment": ("oint", "ointment"),
    "gel": ("gel",),
    "drops": ("drops", "drop"),
    "sachet": ("sachet", "sachets"),
}


@dataclass(frozen=True)
class Candidate:
    product_id: int
    label: str
    score: float


def same_medicine(a: str, b: str) -> bool:
    """Two catalogue entries that are the same medicine written differently ('Rovista 10mg' and
    'rovista tablets 10mg (1 strip = 10 tablets)'): same first name word, no conflicting
    strength. A runner-up like that is not a reason for doubt."""
    wa, wb = _name_words(a), _name_words(b)
    if not wa or not wb or SequenceMatcher(None, wa[0], wb[0]).ratio() < 0.9:
        return False
    na, nb = _numbers(a.lower()), _numbers(b.lower())
    return not (na and nb and na != nb)


@dataclass(frozen=True)
class Match:
    product_id: int | None  # None: nothing close enough to propose (suggestions only)
    score: float  # 0..1
    ambiguous: bool = False
    candidates: tuple[Candidate, ...] = field(default=())


def fix_ocr(text: str) -> str:
    """Undo common OCR digit/letter swaps, lower-cased."""
    t = text.lower()
    t = re.sub(r"(?<=\d)o(?=\d|\s*(?:mg|ml|mcg|g)\b)", "0", t)  # 25omg -> 250mg
    t = re.sub(r"(?<=[a-z])0(?=[a-z])|(?<=[a-z]{2})0\b|\b0(?=[a-z]{2})", "o", t)  # cap0ten
    t = re.sub(r"(?<=\d)m1\b", "ml", t)  # 120m1 -> 120ml
    t = re.sub(r"(?<=[\d/])s(?=\d)|\bs(?=\d*\s*mg\b)", "5", t)  # 50/s00mg, smg -> 5mg
    return t


def _numbers(text: str) -> set[str]:
    found: set[str] = set()
    for m in _STRENGTH.finditer(text):
        found |= {str(float(n)).rstrip("0").rstrip(".") for n in re.findall(r"\d+(?:\.\d+)?", m[0])}
    return found


def _name_words(text: str) -> list[str]:
    t = _STRENGTH.sub(" ", fix_ocr(text)).replace("-", " ")  # "telmis-a" == "telmis a"
    words = []
    for raw in re.findall(r"[a-z0-9][a-z0-9']*", t):
        w = re.sub(r"^\d{3,}(?=[a-z])", "", raw)  # "0300025nicoril" -> nicoril
        w = w.strip("-'")
        if w and w not in _NOISE and not re.fullmatch(r"[\d.x/]+s?", w):
            words.append(w)
    return words


def _form(text: str) -> str | None:
    words = set(re.findall(r"[a-z]+", text.lower()))
    for form, keys in _FORMS.items():
        if words & set(keys):
            return form
    return None


def _label(brand: str, strength: str) -> str:
    return brand if strength in ("", "-") else f"{brand} {strength}"


def score_candidate(line: str, brand: str, strength: str, dosage_form: str) -> float:
    """0..1: how sure we are that `line` (as printed on the invoice) is this product."""
    line_words = _name_words(line)
    brand_words = _name_words(brand)
    if not line_words or not brand_words:
        return 0.0
    target = " ".join(brand_words)
    n = len(brand_words)
    # The brand must equal a run of words on the line (the name usually starts the line, so
    # only the first few positions are tried).
    name = 0.0
    for start in range(min(4, len(line_words))):
        first = SequenceMatcher(None, brand_words[0], line_words[start]).ratio()
        for size in {n, n + 1} if n > 1 else {1, 2}:
            window = " ".join(line_words[start : start + size])
            if window:
                ratio = SequenceMatcher(None, target, window).ratio()
                # The brand's own first word must agree: "Rigix Cherry" is not "IVIX ... CHERRY".
                if first < 0.75:
                    ratio *= 0.8
                # Names start the line; "MR-2" found at the end of "VASTAREL MR" is weaker.
                if start > 0:
                    ratio *= 0.85
                name = max(name, ratio)
    score = name

    wanted = _numbers(fix_ocr(line))
    have = _numbers(f"{brand} {strength}".lower())
    if wanted and have:
        if have == wanted:
            pass
        elif have <= wanted or wanted <= have:
            score *= 0.95  # one strength of a combination missing
        else:
            score *= 0.7  # 10 mg is not 20 mg
    elif wanted and not have:
        score *= 0.93  # strength not recorded for this product: can't confirm it

    line_form = _form(line)
    product_form = dosage_form if dosage_form != "other" else _form(brand)
    if line_form and product_form and line_form != product_form:
        score *= 0.85
    return round(min(score, 1.0), 3)


async def match_product(session: AsyncSession, description: str) -> Match | None:
    """The closest catalogue product with its score and runners-up; None if nothing is close."""
    words = _name_words(description)
    if not words or sum(len(w) for w in words) < 3:
        return None
    needle = " ".join(words[:4])
    brand = func.lower(Product.brand_name)
    sim = func.greatest(
        func.similarity(brand, needle),
        func.word_similarity(needle, brand),
        func.word_similarity(func.split_part(brand, " ", 1), needle),
    )
    rows = (
        await session.execute(
            select(Product.id, Product.brand_name, Product.strength, Product.dosage_form)
            .where(sim > 0.3)
            .order_by(sim.desc())
            .limit(40)
        )
    ).all()
    scored = sorted(
        (
            Candidate(int(pid), _label(b, s), score_candidate(description, b, s, f))
            for pid, b, s, f in rows
        ),
        key=lambda c: c.score,
        reverse=True,
    )
    top = tuple(c for c in scored[:3] if c.score >= 0.3)
    if not top or top[0].score < MIN_SCORE:
        return None if not top else Match(None, 0.0, True, top)
    best = top[0]
    rivals = [c for c in scored[1:10] if not same_medicine(best.label, c.label)]
    runner = rivals[0].score if rivals else 0.0
    # Show the best, then the strongest DIFFERENT medicines as alternatives.
    shown = (best, *rivals[:2])
    return Match(best.product_id, best.score, best.score - runner < AMBIGUOUS_GAP, shown)


async def match_supplier(session: AsyncSession, header_text: str) -> tuple[int, str] | None:
    """The active supplier whose name appears best in the top of the invoice."""
    text = header_text.lower()
    if not text.strip():
        return None
    sim = func.word_similarity(func.lower(Supplier.name), text)
    row = (
        await session.execute(
            select(Supplier.id, Supplier.name, sim)
            .where(Supplier.is_active.is_(True), sim > 0.6)
            .order_by(sim.desc())
            .limit(1)
        )
    ).first()
    return (int(row[0]), str(row[1])) if row else None
