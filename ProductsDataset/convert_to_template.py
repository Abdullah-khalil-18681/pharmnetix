"""Convert the public Pakistani medicine dataset to the PharmNetix import template.

Source: https://huggingface.co/datasets/ShahanMalik/medicine_data (collected from dawaai.pk,
no licence stated: fine for this university project, do not redistribute or use commercially).
Download it to ProductsDataset/source/medicines_final.json, then:

    python -I ProductsDataset/convert_to_template.py

Mapping (decision 29 Nov 2026):
- brand, generic, manufacturer, pack size: as published; category only if 10+ products use it
- strength: taken from the brand name when printed there (e.g. "10 mg/160 mg"), else "-"
- dosage form: from words in the name/pack (tablet, syrup, vial ...), else "other"
- base unit "pack": stock is counted in packs and MRP is per pack, so prices are never applied
  to a single tablet by mistake. Add strip/tablet units per product later if needed.
- MRP and retail price = the original (non-discounted) price; no price -> imported inactive
- requires_prescription as published; is_controlled "no" (the source does not say; set it
  for controlled medicines by hand)

The app accepts at most 5000 rows per upload, so the output is split into numbered files.
"""

import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source" / "medicines_final.json"
OUT_DIR = HERE / "import"
ROWS_PER_FILE = 5000
MIN_CATEGORY_SIZE = 10
COLUMNS = [
    "brand_name", "generic_name", "strength", "dosage_form", "pack_size", "base_unit",
    "manufacturer", "category", "mrp", "retail_price", "reorder_level", "is_controlled",
    "requires_prescription", "barcode",
]  # fmt: skip

STRENGTH = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|gm|ml|iu|%)"
    r"(?:\s*(?:/|\+)\s*\d+(?:\.\d+)?\s*(?:mg|mcg|µg|g|gm|ml|iu|%)?)*",
    re.IGNORECASE,
)
# First match wins: more specific words first.
FORMS = [
    ("suppository", r"\bsupp(?:ository|ositories)?\b"),
    ("infusion", r"\binfusion\b|\bi\.?v\.? (?:bag|drip)\b"),
    ("injection", r"\binj(?:ection)?s?\b|\bvials?\b|\bampoules?\b|\bamps?\b|\bpre-?filled\b"),
    ("inhaler", r"\binhaler\b|\brotacaps?\b|\bevohaler\b|\baccuhaler\b"),
    ("suspension", r"\bsusp(?:ension)?\b"),
    ("syrup", r"\bsyrup\b|\bsyp\b|\belixir\b"),
    ("drops", r"\bdrops?\b"),
    ("ointment", r"\boint(?:ment)?\b"),
    ("cream", r"\bcream\b"),
    ("gel", r"\bgel\b"),
    ("lotion", r"\blotion\b"),
    ("spray", r"\bspray\b"),
    ("sachet", r"\bsachets?\b"),
    ("powder", r"\bpowder\b"),
    ("solution", r"\bsol(?:ution)?\b|\bmouthwash\b"),
    ("patch", r"\bpatch(?:es)?\b"),
    ("capsule", r"\bcap(?:sule)?s?\b"),
    ("tablet", r"\btab(?:let)?s?\b"),
]
DEVICE_CATEGORY = re.compile(r"device|equipment|monitor|syringe|bandage|dressing", re.I)


def tidy(value: object, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def form_of(text: str, category: str) -> str:
    for form, pattern in FORMS:
        if re.search(pattern, text, re.IGNORECASE):
            return form
    return "device" if DEVICE_CATEGORY.search(category) else "other"


def money(value: object) -> str:
    try:
        amount = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    return f"{amount:.2f}" if amount > 0 else ""


def main() -> int:
    rows = json.loads(SOURCE.read_text(encoding="utf-8"))
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    skipped = 0
    for r in rows:
        brand = tidy(r.get("brand_name"), 120)
        generic = tidy(r.get("generic_name"), 160)
        if not brand or not generic:
            skipped += 1
            continue
        pack = tidy(r.get("pack_size"), 60) or "-"
        category = tidy(r.get("category"), 80)
        strength_match = STRENGTH.search(brand)
        strength = tidy(strength_match.group(0), 60) if strength_match else "-"
        form = form_of(f"{brand} {pack}", category)
        # Same rule the app uses to spot duplicates: brand|strength|form|pack, ignoring spacing.
        key = "|".join(re.sub(r"[\s\-_.]+", "", x.lower()) for x in (brand, strength, form, pack))
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        price = money(r.get("price_original")) or money(r.get("price_pkr"))
        out.append(
            {
                "brand_name": brand,
                "generic_name": generic,
                "strength": strength,
                "dosage_form": form,
                "pack_size": pack,
                "base_unit": "pack",
                "manufacturer": tidy(r.get("manufacturer"), 120),
                "category": category,
                "mrp": price,
                "retail_price": price,
                "reorder_level": "",
                "is_controlled": "no",
                "requires_prescription": "yes" if r.get("requires_prescription") else "no",
                "barcode": "",
            }
        )

    # The source has ~880 free-text categories, half used once. Keep the common ones (spelling
    # unified by case) so the category filter stays usable; the rest stay uncategorised.
    counts: dict[str, int] = {}
    spelling: dict[str, str] = {}
    for row in out:
        low = row["category"].lower()
        counts[low] = counts.get(low, 0) + 1
        spelling.setdefault(low, row["category"])
    for row in out:
        low = row["category"].lower()
        row["category"] = spelling[low] if low and counts[low] >= MIN_CATEGORY_SIZE else ""

    OUT_DIR.mkdir(exist_ok=True)
    for old in OUT_DIR.glob("medicines_part*.csv"):
        old.unlink()
    for n, start in enumerate(range(0, len(out), ROWS_PER_FILE), start=1):
        path = OUT_DIR / f"medicines_part{n}.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(out[start : start + ROWS_PER_FILE])
        print(f"{path.relative_to(HERE.parent)}: {len(out[start : start + ROWS_PER_FILE])} products")

    forms: dict[str, int] = {}
    for row in out:
        forms[row["dosage_form"]] = forms.get(row["dosage_form"], 0) + 1
    print(f"\n{len(rows)} read, {len(out)} written, {skipped} skipped (blank or duplicate).")
    print("no price (inactive):", sum(1 for row in out if not row["mrp"]))
    print("strength found:", sum(1 for row in out if row["strength"] != "-"))
    print("forms:", dict(sorted(forms.items(), key=lambda kv: -kv[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
