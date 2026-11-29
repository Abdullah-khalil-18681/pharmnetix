"""Rule-based invoice parsing (ADR-007). Row texts are real OCR output from the PNX-010 spike."""

from datetime import date
from decimal import Decimal

import pytest

from app.modules.invoices import parser

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize(
    ("text", "expected", "corrected"),
    [
        ("6-28", date(2028, 6, 30), False),
        ("16-28", date(2028, 6, 30), True),  # '/' read as '1'
        ("77-28", date(2028, 7, 31), True),  # '/' read as '7'
        ("11-28", date(2028, 11, 30), False),  # a real November, not corrected
        ("Apr-2028", date(2028, 4, 30), False),
        ("02/2027", date(2027, 2, 28), False),
        ("01/08/2029", date(2029, 8, 31), False),  # day 1 = the whole month
        ("15-03-2028", date(2028, 3, 15), False),
        ("01/13/2028", None, False),
        ("0.00", None, False),  # a price, not an expiry
        ("1-1402", None, False),  # part of an ID number
    ],
)
def test_parse_expiry(text: str, expected: date | None, corrected: bool) -> None:
    parsed, _, was_corrected = parser.parse_expiry(text)
    assert parsed == expected
    assert was_corrected is corrected


def test_premier_row_with_corrected_expiry() -> None:
    row = (
        "| 1137 | * LOPRIN TABLETS 75 MG | 0.00 | 69.66 | 8 / | 0 | 262144 16-28 | 557 | "
        "0.00% | 0.00% | 000 | 000 | 57"
    )
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert line.description == "LOPRIN TABLETS 75 MG"
    assert (line.batch_no, line.expiry_text) == ("262144", "06/2028")
    assert (line.quantity, line.rate, line.line_total) == (8, Decimal("69.66"), Decimal("557"))
    assert parser.FLAG_EXPIRY_CORRECTED in line.flags


def test_quantity_and_rate_are_not_swapped() -> None:
    row = '3 9622 | * TAGIP 100 MG TAB 14S | 0.00 | 595.00 | 2", | 0 | 262460 77-28 | 1190 | 0.00%'
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert (line.quantity, line.rate, line.line_total) == (2, Decimal("595.00"), Decimal("1190"))
    assert line.expiry_text == "07/2028"


def test_udl_row_with_month_name_expiry() -> None:
    row = "_ TENORMINTAB 100 MG 21S | 1 | 265D004 | Apr-2028 | 540.35 | 540.35 | 2.70 | 543.05"
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert (line.batch_no, line.expiry_date) == ("265D004", date(2028, 4, 30))
    assert line.quantity == 1 and line.rate == Decimal("540.35")


def test_al_qamar_rows_with_full_date_expiry() -> None:
    # Real OCR rows (Nov 2026 photos): full dates, item codes, stray marks around the batch.
    row = (
        "1 420/MOVCOL SACHET 20°S | 12388086 01/08/2029 | 1 | - 1156.00 | 1156.00 0.00 | "
        "5.20 | 1,161.78"
    )
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert line.description == "MOVCOL SACHET 20°S"
    assert (line.batch_no, line.expiry_date) == ("12388086", date(2029, 8, 31))
    assert (line.quantity, line.rate, line.line_total) == (
        1,
        Decimal("1156.00"),
        Decimal("1156.00"),
    )

    glued = "4 004/RULING 20MG CAP 14's | “2RU209° 01/11/2027 i | TT | CTT | Ge"
    line = parser.parse_line(glued, TODAY)
    assert line is not None
    assert (line.description, line.batch_no) == ("RULING 20MG CAP 14's", "2RU209")
    assert line.expiry_date == date(2027, 11, 30)
    assert parser.FLAG_MATH in line.flags  # amounts unreadable: left for the reviewer

    quoted = "S OOS/RULING40MG CAP 14‘s | = | 4RU179 “01/09/2028 ~~ | i= | 408.00"  # noqa: RUF001
    line = parser.parse_line(quoted, TODAY)
    assert line is not None and line.batch_no == "4RU179"


def test_tiny_amounts_are_not_forced_to_match() -> None:
    row = "3 136/CRESTAT 10MG TAB 10's | FOOO06 § 01/07/2028 | 1 | . | 448,80 | 2.20 | 451%"
    line = parser.parse_line(row, TODAY)
    assert line is not None and line.quantity is None  # not "1 x 2.20 = 3"


def test_non_product_rows_are_ignored() -> None:
    assert parser.parse_line("§ CNIC# Tas | SHOP 38201-1402 danas NO S", TODAY) is None
    assert parser.parse_line("612 | 0 | 0 | 0.00 | 0.00 | 612", TODAY) is None
    assert parser.parse_line("Advance Tax u/s 236(h) | 27.54", TODAY) is None
    assert parser.parse_line("Net Amount | 1645.28", TODAY) is None  # not batch 164 + exp 5.28


def test_unreadable_amounts_are_flagged_not_guessed() -> None:
    row = "7 13767 * TRIFORGE $/160/12.5 TABS 4X7 | 0.00 | 428.40 | He | 0 | 261721 /5-28 | 428"
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert line.batch_no == "261721" and line.quantity is None
    assert parser.FLAG_MATH in line.flags


def test_expired_line_is_flagged() -> None:
    line = parser.parse_line("PANADOL 500MG | 10 | 140.00 | AB1234 03/2026 | 1400.00", TODAY)
    assert line is not None and parser.FLAG_EXPIRED in line.flags


def test_parse_header() -> None:
    text = "\n".join(
        [
            "Al Qamar",
            "Invoice Date : | 19/11/2026 | Sale Order # 1037050",  # 'Invoice ...' without a number
            "Invoice # | 0761941 | DSS Id : 0152156",
            "Gross Amount : | =7,209.42",
            "Net Total : | =7,220.00",
        ]
    )
    header = parser.parse_header(text)
    assert header.invoice_number == "0761941"
    assert header.invoice_date == date(2026, 11, 19)
    assert header.total == Decimal("7220.00")


# ---- rows from real photos (29 Nov 2026): ticked quantities, decimal commas, no batches ------


def test_decimal_comma_and_ticked_quantity() -> None:
    # Premier: rate "595,00" (decimal comma); the quantity 3 has a tick drawn through it.
    row = (
        "2 35487 * AVSAR 80/5MG TABLET 20S | 0.00 | 595,00 | 3 7, | 0 | 6H149 6-28 | 1785 | "
        "0,00% | 0.00% | 0.00 | 0.00 | 785"
    )
    line = parser.parse_line(row, TODAY)
    assert line is not None and line.description == "AVSAR 80/5MG TABLET 20S"
    assert (line.quantity, line.rate, line.line_total) == (3, Decimal("595.00"), Decimal("1785"))


def test_quantity_worked_out_when_unreadable_and_flagged() -> None:
    # Quantity circled by hand ("@ YY"): 571 = 2 x 285.60, rounded to the rupee.
    row = (
        "12 18203 * DIAJARD 25MG TABLETS 2X7S | 0.00 | 285.60 | @ YY | 0 | 262826 /8-28 | 571 | "
        "0.00% | 0.00%"
    )
    line = parser.parse_line(row, TODAY)
    assert line is not None
    assert (line.quantity, line.rate, line.line_total) == (2, Decimal("285.60"), Decimal("571"))
    assert parser.FLAG_QTY_INFERRED in line.flags


def test_lost_decimal_point_and_item_codes_are_not_amounts() -> None:
    # "40800" is 408.00 with the point lost, not 100 x 408.
    lost = "S OOS/RULING40MG CAP 14s | = | 4RU179 01/09/2028 ~~ | i= | 408.00 | 40800 BOOS"
    line = parser.parse_line(lost, TODAY)
    assert line is not None and line.quantity is None
    # The item code 19604 comes before the rate, so it cannot be the amount.
    code = "} | 16 19604 *KESTINE20MG TABLETS 14S | 0.00 | 403,75 | 1 | Te | ale pes"
    assert parser.parse_line(code, TODAY) is None


def test_invoice_without_batches_still_lists_products() -> None:
    # Friend Trader (FMCG): no batch or expiry printed; quantity unreadable on row 2.
    rows = [
        "1 | ME time Egg M-P | ee | 13.72 (4.00%) | 329.18] | 329.18!",
        "3 | High tea Zeera H-R | 2 | | __ 304.80 | 12.19 (4.00%) | 292.61| 585.22",
    ]
    first, third = (parser.parse_line(r, TODAY) for r in rows)
    assert first is not None and third is not None
    assert first.description == "ME time Egg M-P" and first.batch_no == ""
    assert first.expiry_date is None and parser.FLAG_NO_BATCH in first.flags
    assert (third.quantity, third.rate, third.line_total) == (
        2,
        Decimal("292.61"),
        Decimal("585.22"),
    )


def test_unbatched_rows_drop_codes_and_skip_summaries() -> None:
    # Butterfly: barcode and tariff code (9619.0030) are not part of the name or the price.
    row = (
        "0943 Period Pants L48 x 2 8964003018412 9619.0030 48 | - | 2 | 170.00 | 154.31 | "
        "308.61 7.69 | 23.74 | 35.00 | 273.62 0.00 | 0.00 | 273.62 | 6.84 280.46"
    )
    line = parser.parse_line(row, TODAY)
    assert line is not None and line.description == "Period Pants L48 x 2"
    assert (line.quantity, line.rate) == (2, Decimal("154.31"))
    for summary in (
        "(c) Pass On GT 2% | 107.65 | pet | ne|_ 4,884",
        "Sub Amount 1,295.00 | 1,295.00",
        "Gross Amount:| 5,382.61 | 5,382.61",
    ):
        assert parser.parse_line(summary, TODAY) is None, summary
