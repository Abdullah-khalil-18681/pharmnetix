"""Confirming an invoice into stock (REQ-IVP-08, 09, 11, 12) and rejecting it (REQ-IVP-13).

Confirmation is ONE transaction: batches are created or topped up, one `purchase_in` ledger
movement is written per line, and the invoice is locked. If anything fails, nothing is saved.
"""

import hashlib
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError
from app.core.time import today, utcnow
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Product
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch
from app.modules.invoices.models import Invoice, InvoiceLine

CENT = Decimal("0.01")


class PossibleDuplicateInvoiceError(ConflictError):
    code = "possible_duplicate"


def unit_factor(product: Product, unit: str | None) -> int | None:
    """Base units in one `unit` of this product (box -> 100 tablets); None if unknown."""
    if not unit or unit == product.base_unit:
        return 1
    return next((u.factor for u in product.units if u.name == unit), None)


@dataclass(frozen=True)
class PriceInfo:
    last_rate: Decimal  # previous purchase price, expressed in this line's unit
    change_pct: float


async def price_info(
    session: AsyncSession, line: InvoiceLine, product: Product, invoice_id: int
) -> PriceInfo | None:
    """Compare with the product's most recent CONFIRMED purchase (REQ-IVP-09)."""
    factor = unit_factor(product, line.unit)
    if line.rate is None or not factor:
        return None
    previous = (
        await session.execute(
            select(InvoiceLine.rate, InvoiceLine.unit)
            .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
            .where(
                InvoiceLine.product_id == product.id,
                Invoice.status == "confirmed",
                Invoice.id != invoice_id,
                InvoiceLine.rate.is_not(None),
            )
            .order_by(Invoice.decided_at.desc(), InvoiceLine.id.desc())
            .limit(1)
        )
    ).first()
    if previous is None:
        return None
    prev_factor = unit_factor(product, previous.unit)
    if not prev_factor or not previous.rate:
        return None
    last = (Decimal(previous.rate) / prev_factor * factor).quantize(CENT, ROUND_HALF_UP)
    if last == 0:
        return None
    return PriceInfo(last, float((line.rate - last) / last * 100))


def _norm(text: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (text or "").upper())


def fingerprint(invoice: Invoice) -> str:
    lines = sorted(f"{_norm(x.batch_no)}:{x.quantity or 0}" for x in invoice.lines)
    parts = [
        str(invoice.supplier_id or ""),
        _norm(invoice.invoice_number),
        invoice.invoice_date.isoformat() if invoice.invoice_date else "",
        str(invoice.total.quantize(CENT)) if invoice.total is not None else "",
        *lines,
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


async def find_duplicates(session: AsyncSession, invoice: Invoice) -> list[Invoice]:
    """Other open or confirmed invoices that look like the same paper invoice."""
    number = _norm(invoice.invoice_number)
    same_number = (
        (Invoice.supplier_id == invoice.supplier_id)
        & (
            func.upper(func.regexp_replace(Invoice.invoice_number, "[^A-Za-z0-9]", "", "g"))
            == number
        )
        if invoice.supplier_id and number
        else None
    )
    same_print = Invoice.fingerprint == fingerprint(invoice)
    match = same_print if same_number is None else (same_number | same_print)
    rows = await session.scalars(
        select(Invoice)
        .where(
            Invoice.id != invoice.id,
            Invoice.status.in_(("needs_review", "confirmed")),
            match,
        )
        .order_by(Invoice.uploaded_at.desc())
        .limit(5)
    )
    return list(rows.all())


def confirm_problems(invoice: Invoice, products: dict[int, Product]) -> list[str]:
    """Everything that must be fixed before stock can be updated, in plain words."""
    problems = []
    if invoice.status != "needs_review":
        problems.append("Only an invoice waiting for review can be confirmed.")
    if invoice.supplier_id is None:
        problems.append("Choose the supplier.")
    if not invoice.invoice_number:
        problems.append("Enter the invoice number.")
    if invoice.invoice_date is None:
        problems.append("Enter the invoice date.")
    if not invoice.lines:
        problems.append("Add at least one line.")
    for line in invoice.lines:
        n = f"Line {line.line_no}"
        product = products.get(line.product_id) if line.product_id else None
        if product is None:
            problems.append(f"{n}: choose the product.")
        elif unit_factor(product, line.unit) is None:
            problems.append(f"{n}: '{line.unit}' is not a unit of {product.brand_name}.")
        if not line.batch_no:
            problems.append(f"{n}: enter the batch number.")
        if line.expiry_date is None:
            problems.append(f"{n}: enter the expiry date.")
        elif line.expiry_date <= today():
            problems.append(f"{n}: the batch has already expired; remove the line or reject.")
        if not line.quantity:
            problems.append(f"{n}: enter the quantity.")
        if line.rate is None:
            problems.append(f"{n}: enter the rate.")
    return problems


async def _products(session: AsyncSession, invoice: Invoice) -> dict[int, Product]:
    ids = {x.product_id for x in invoice.lines if x.product_id}
    if not ids:
        return {}
    rows = await session.scalars(select(Product).where(Product.id.in_(ids)))
    return {p.id: p for p in rows.unique().all()}


async def readiness(session: AsyncSession, invoice: Invoice) -> list[str]:
    return confirm_problems(invoice, await _products(session, invoice))


async def confirm(
    session: AsyncSession,
    invoice: Invoice,
    actor: User,
    override_reason: str | None,
    client: ClientInfo,
) -> Invoice:
    products = await _products(session, invoice)
    problems = confirm_problems(invoice, products)
    if problems:
        raise BusinessRuleError(
            "The invoice is not ready to confirm.",
            details=[{"field": "invoice", "issue": p} for p in problems],
        )

    duplicates = [d for d in await find_duplicates(session, invoice) if d.status == "confirmed"]
    if duplicates and not (override_reason and override_reason.strip()):
        raise PossibleDuplicateInvoiceError(
            "This looks like an invoice that was already confirmed. Check the earlier one; if it "
            "really is a different invoice, confirm again with a reason.",
            details=[
                {"field": "invoice", "issue": f"#{d.id} {d.invoice_number or ''} ({d.status})"}
                for d in duplicates
            ],
        )

    units_in = 0
    try:
        for line in invoice.lines:
            product = products[line.product_id]  # type: ignore[index]  # checked above
            factor = unit_factor(product, line.unit) or 1
            assert line.quantity and line.rate is not None and line.expiry_date and line.batch_no
            units = (line.quantity + (line.bonus or 0)) * factor
            paid = line.line_total if line.line_total is not None else line.rate * line.quantity
            cost = (paid / units).quantize(CENT, ROUND_HALF_UP)  # bonus units lower the real cost

            batch = await session.scalar(
                select(Batch).where(Batch.product_id == product.id, Batch.batch_no == line.batch_no)
            )
            if batch is None:
                batch = Batch(
                    product_id=product.id,
                    batch_no=line.batch_no,
                    expiry_date=line.expiry_date,
                    cost_price=cost,
                    supplier_id=invoice.supplier_id,
                    qty_on_hand=0,
                )
                session.add(batch)
                await session.flush()
            elif batch.expiry_date != line.expiry_date:
                raise BusinessRuleError(
                    f"Line {line.line_no}: batch {batch.batch_no} is already in stock with expiry "
                    f"{batch.expiry_date:%m/%Y}, but this invoice says {line.expiry_date:%m/%Y}. "
                    "Check the pack and correct the expiry.",
                    details=[{"field": "expiry_text", "issue": f"line {line.line_no}"}],
                )
            await ledger.move(
                session,
                batch_id=batch.id,
                qty_delta=units,
                type=ledger.PURCHASE_IN,
                user_id=actor.id,
                ref_type="invoice",
                ref_id=str(invoice.id),
            )
            units_in += units

    except Exception:
        # All or nothing (REQ-IVP-12): undo any batches/movements already written for this invoice.
        await session.rollback()
        raise

    invoice.fingerprint = fingerprint(invoice)
    invoice.duplicate_override = override_reason.strip() if duplicates and override_reason else None
    invoice.status = "confirmed"
    invoice.decided_by = actor.id
    invoice.decided_at = utcnow()
    await audit.record(
        session,
        action="invoice.confirmed",
        entity="invoice",
        entity_id=str(invoice.id),
        actor_id=actor.id,
        after={
            "lines": len(invoice.lines),
            "units_in": units_in,
            "total": str(invoice.total) if invoice.total is not None else None,
            "duplicate_override": invoice.duplicate_override,
        },
        ip=client.ip,
    )
    await session.commit()
    return invoice


async def reject(
    session: AsyncSession, invoice: Invoice, actor: User, reason: str, client: ClientInfo
) -> Invoice:
    if invoice.status not in ("needs_review", "processing"):
        raise BusinessRuleError("Only an invoice that is not yet confirmed can be rejected.")
    invoice.status = "rejected"
    invoice.reject_reason = reason.strip()
    invoice.decided_by = actor.id
    invoice.decided_at = utcnow()
    await audit.record(
        session,
        action="invoice.rejected",
        entity="invoice",
        entity_id=str(invoice.id),
        actor_id=actor.id,
        after={"reason": invoice.reject_reason},
        ip=client.ip,
    )
    await session.commit()
    return invoice
