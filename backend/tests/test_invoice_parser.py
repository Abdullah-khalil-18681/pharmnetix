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
