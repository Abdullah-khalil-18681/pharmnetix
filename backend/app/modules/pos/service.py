"""Point of sale rules (SRS 4.5). `quote()` and `sell()` share one pricing/allocation routine, so
what the cashier sees on screen is exactly what the receipt says.

- FEFO: the earliest-expiring non-expired batches are taken first (REQ-POS-02); another batch
  can be chosen with a reason. Expired stock is never sold (REQ-POS-04, ledger also blocks it).
- Price per unit comes from the per-pack catalogue price, never above MRP (REQ-POS-12).
- Discounts above the owner's limit, and every controlled medicine, need a pharmacist/owner
  approval given at the counter with their own credentials (REQ-POS-03, REQ-POS-05).
- The sale and its stock movements are one transaction (REQ-POS-11).
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError, BusinessRuleError, NotFoundError
from app.core.time import today
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.auth.security import verify_password
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Product, ProductBarcode
from app.modules.catalogue.pricing import price_for, product_label, unit_factor
from app.modules.catalogue.service import name_match
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch
from app.modules.inventory.service import thresholds
from app.modules.pos.models import (
    DayClosing,
    HeldBill,
    Sale,
    SaleLine,
    SaleLineBatch,
    SaleReturn,
    SaleReturnLine,
)
from app.modules.pos.schemas import Approval, Cart, ReturnIn, SaleIn
from app.modules.settings import service as settings
from app.modules.settings.registry import MAX_DISCOUNT

CENT = Decimal("0.01")


class ApprovalRequiredError(AppError):
    status_code = 422  # Unprocessable Content
    code = "approval_required"


class ApprovalRejectedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "approval_rejected"


def can_approve(user: User) -> bool:
    """Pharmacist (approves controlled sales) or owner (manages settings)."""
    codes = user.permission_codes
    return P.POS_APPROVE_CONTROLLED in codes or P.SETTINGS_MANAGE in codes


def receipt_no(sale_id: int) -> str:
    return f"S-{sale_id:06d}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


@dataclass
class PlannedLine:
    product: Product
    unit: str
    qty: int
    base_qty: int
    unit_price: Decimal
    gross: Decimal
    discount: Decimal
    line_total: Decimal
    allocations: list[tuple[Batch, int]]
    prescription: dict[str, Any] | None
    batch_reason: str | None


@dataclass
class Plan:
    quote: dict[str, Any]
    lines: list[PlannedLine] = field(default_factory=list)


async def _available_batches(
    session: AsyncSession, product_ids: set[int]
) -> dict[int, list[Batch]]:
    if not product_ids:
        return {}
    rows = await session.scalars(
        select(Batch)
        .where(
            Batch.product_id.in_(product_ids),
            Batch.qty_on_hand > 0,
            Batch.expiry_date > today(),
        )
        .order_by(Batch.expiry_date, Batch.id)
    )
    grouped: dict[int, list[Batch]] = defaultdict(list)
    for b in rows.unique().all():
        grouped[b.product_id].append(b)
    return grouped


def _unavailable_line(product_id: int, qty: int, unit: str | None) -> dict[str, Any]:
    """Keeps quote lines aligned with cart lines when a product cannot be sold."""
    return {
        "product_id": product_id,
        "description": "Not available for sale",
        "unit": unit or "",
        "qty": qty,
        "base_qty": 0,
        "unit_price": None,
        "gross": Decimal(0),
        "discount": Decimal(0),
        "line_total": Decimal(0),
        "available": 0,
        "allocations": [],
        "is_controlled": False,
        "requires_prescription": False,
        "problems": ["This product is not available for sale."],
        "warnings": [],
    }


class PosService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ---- search (REQ-POS-01) ----------------------------------------------------------------

    async def search(self, q: str, limit: int) -> list[dict[str, Any]]:
        text = q.strip()
        if not text:
            return []
        by_barcode = (
            await self.session.scalars(
                select(ProductBarcode.product_id).where(ProductBarcode.code == text)
            )
        ).all()
        stmt = select(Product).where(Product.is_active.is_(True))
        if by_barcode:
            stmt = stmt.where(Product.id.in_(by_barcode))
        else:
            match, rank = name_match(text)
            stmt = stmt.where(match).order_by(rank.desc(), Product.brand_name)
            await self.session.execute(sql_text("SET LOCAL enable_seqscan = off"))
        products = (await self.session.scalars(stmt.limit(limit))).unique().all()
        return await self._hits(products)

    async def products(self, ids: list[int]) -> list[dict[str, Any]]:
        """The same view as search, for known products (e.g. resuming a held bill)."""
        rows = await self.session.scalars(select(Product).where(Product.id.in_(ids)))
        by_id = {p.id: p for p in rows.unique().all()}
        return await self._hits([by_id[i] for i in dict.fromkeys(ids) if i in by_id])

    async def _hits(self, products: Sequence[Product]) -> list[dict[str, Any]]:
        batches = await _available_batches(self.session, {p.id for p in products})
        limits = await thresholds(self.session)
        on = today()
        hits = []
        for p in products:
            stock = batches.get(p.id, [])
            nearest = stock[0].expiry_date if stock else None
            days = (nearest - on).days if nearest else None
            units = [(p.base_unit, 1), *((u.name, u.factor) for u in p.units)]
            hits.append(
                {
                    "product_id": p.id,
                    "brand_name": p.brand_name,
                    "generic_name": p.generic_name,
                    "strength": p.strength,
                    "dosage_form": p.dosage_form,
                    "pack_size": p.pack_size,
                    "base_unit": p.base_unit,
                    "price_unit": p.price_unit,
                    "units": [
                        {"unit": name, "factor": factor, "price": self._unit_price(p, name)}
                        for name, factor in units
                    ],
                    "available": sum(b.qty_on_hand for b in stock),
                    "nearest_expiry": nearest,
                    "days_to_expiry": days,
                    "near_expiry": days is not None and days <= limits.urgent,
                    "is_controlled": p.is_controlled,
                    "requires_prescription": p.requires_prescription,
                    "is_active": p.is_active,
                }
            )
        return hits

    @staticmethod
    def _unit_price(product: Product, unit: str) -> Decimal | None:
        retail = price_for(product, unit, "retail")
        mrp = price_for(product, unit, "mrp")
        if retail is None:
            return None
        return min(retail, mrp) if mrp is not None else retail  # never above MRP (POS-12)

    # ---- quote ------------------------------------------------------------------------------

    async def plan(self, cart: Cart, seller: User) -> Plan:
        ids = {line.product_id for line in cart.lines}
        products = {
            p.id: p
            for p in (await self.session.scalars(select(Product).where(Product.id.in_(ids))))
            .unique()
            .all()
        }
        batches = await _available_batches(self.session, ids)
        remaining = {b.id: b.qty_on_hand for group in batches.values() for b in group}
        limits = await thresholds(self.session)
        max_discount = int(await settings.get(self.session, MAX_DISCOUNT))
        approver = can_approve(seller)
        on = today()

        out_lines: list[dict[str, Any]] = []
        planned: list[PlannedLine] = []
        problems: list[str] = []
        warnings: list[str] = []
        approval_needed: list[str] = []

        for n, line in enumerate(cart.lines, start=1):
            product = products.get(line.product_id)
            if product is None or not product.is_active:
                problems.append(f"Line {n}: this product is not available for sale.")
                out_lines.append(_unavailable_line(line.product_id, line.qty, line.unit))
                continue
            name = product_label(product.brand_name, product.strength)
            line_problems: list[str] = []
            line_warnings: list[str] = []
            unit = line.unit or product.price_unit
            factor = unit_factor(product, unit)
            if factor is None:
                line_problems.append(f"'{unit}' is not a unit of {name}.")
                factor = 1
            base_qty = line.qty * factor
            unit_price = self._unit_price(product, unit)
            if unit_price is None:
                line_problems.append(f"{name} has no price yet.")
            gross = _money((unit_price or Decimal(0)) * line.qty)
            discount = _money(line.discount)
            if discount > gross:
                line_problems.append("The discount is larger than the line amount.")

            allocations: list[tuple[Batch, int]] = []
            if line.batch_id is not None:
                chosen = next(
                    (b for b in batches.get(product.id, []) if b.id == line.batch_id), None
                )
                if chosen is None:
                    line_problems.append("The chosen batch is not available (empty or expired).")
                elif not line.batch_reason:
                    line_problems.append(
                        "Give a reason for not selling the earliest-expiring batch."
                    )
                elif remaining[chosen.id] < base_qty:
                    line_problems.append(
                        f"Only {remaining[chosen.id]} {product.base_unit} left "
                        f"in batch {chosen.batch_no}."
                    )
                else:
                    allocations.append((chosen, base_qty))
                    remaining[chosen.id] -= base_qty
            else:
                need = base_qty
                for b in batches.get(product.id, []):
                    take = min(need, remaining[b.id])
                    if take > 0:
                        allocations.append((b, take))
                        remaining[b.id] -= take
                        need -= take
                    if need == 0:
                        break
                if need > 0:
                    have = base_qty - need
                    line_problems.append(f"Only {have} {product.base_unit} of {name} in stock.")
                    for b, take in allocations:  # give the stock back for later lines
                        remaining[b.id] += take
                    allocations = []

            for b, _ in allocations:
                days = (b.expiry_date - on).days
                if days <= limits.urgent:
                    line_warnings.append(f"Batch {b.batch_no} expires in {days} days.")
            if product.is_controlled:
                if line.prescription is None:
                    line_problems.append("Controlled medicine: enter the prescription details.")
                if not approver:
                    approval_needed.append(f"Controlled medicine: {name}")
            elif product.requires_prescription:
                line_warnings.append("Prescription medicine: check the customer's prescription.")

            problems += [f"Line {n}: {p}" for p in line_problems]
            warnings += [f"Line {n}: {w}" for w in line_warnings]
            line_total = _money(gross - discount) if discount <= gross else gross
            out_lines.append(
                {
                    "product_id": product.id,
                    "description": name,
                    "unit": unit,
                    "qty": line.qty,
                    "base_qty": base_qty,
                    "unit_price": unit_price,
                    "gross": gross,
                    "discount": discount,
                    "line_total": line_total,
                    "available": sum(b.qty_on_hand for b in batches.get(product.id, [])),
                    "allocations": [
                        {
                            "batch_id": b.id,
                            "batch_no": b.batch_no,
                            "expiry_date": b.expiry_date,
                            "base_qty": q,
                            "near_expiry": (b.expiry_date - on).days <= limits.urgent,
                        }
                        for b, q in allocations
                    ],
                    "is_controlled": product.is_controlled,
                    "requires_prescription": product.requires_prescription,
                    "problems": line_problems,
                    "warnings": line_warnings,
                }
            )
            if not line_problems and unit_price is not None:
                planned.append(
                    PlannedLine(
                        product=product,
                        unit=unit,
                        qty=line.qty,
                        base_qty=base_qty,
                        unit_price=unit_price,
                        gross=gross,
                        discount=discount,
                        line_total=line_total,
                        allocations=allocations,
                        prescription=line.prescription.model_dump() if line.prescription else None,
                        batch_reason=line.batch_reason if line.batch_id else None,
                    )
                )

        subtotal = sum((x["gross"] for x in out_lines), Decimal(0))
        line_discounts = sum((x["discount"] for x in out_lines), Decimal(0))
        bill_discount = _money(cart.bill_discount)
        if bill_discount > subtotal - line_discounts:
            problems.append("The bill discount is larger than the bill.")
        total = max(Decimal(0), subtotal - line_discounts - bill_discount)
        pct = float((line_discounts + bill_discount) / subtotal * 100) if subtotal else 0.0
        if pct > max_discount + 1e-9 and not approver:
            approval_needed.append(f"Discount of {pct:.1f}% is above the {max_discount}% limit")

        quote = {
            "lines": out_lines,
            "subtotal": _money(subtotal),
            "line_discounts": _money(line_discounts),
            "bill_discount": bill_discount,
            "total": _money(total),
            "discount_percent": round(pct, 2),
            "max_discount_percent": max_discount,
            "approval_needed": approval_needed,
            "problems": problems,
            "warnings": warnings,
        }
        return Plan(quote=quote, lines=planned)

    # ---- sell -------------------------------------------------------------------------------

    async def _day_closed(self, on: date) -> bool:
        return bool(
            await self.session.scalar(select(DayClosing.id).where(DayClosing.business_date == on))
        )

    async def verify_approval(self, approval: Approval, client: ClientInfo, why: str) -> User:
        user = await self.session.scalar(
            select(User).where(User.username == approval.username.strip().lower())
        )
        ok = (
            user is not None
            and user.is_active
            and verify_password(user.password_hash, approval.password)
            and can_approve(user)
        )
        await audit.record(
            self.session,
            action="pos.approval_given" if ok else "pos.approval_refused",
            entity="user",
            entity_id=str(user.id) if user else None,
            actor_id=user.id if ok and user else None,
            after={"username": approval.username[:50], "for": why[:200]},
            ip=client.ip,
        )
        if not ok or user is None:
            await self.session.commit()  # keep the refusal in the audit log
            raise ApprovalRejectedError(
                "Approval not accepted. A pharmacist or owner must enter their own username "
                "and password."
            )
        return user

    async def sell(self, data: SaleIn, seller: User, client: ClientInfo) -> Sale:
        on = today()
        if await self._day_closed(on):
            raise BusinessRuleError(
                "Today's till has been closed. No more sales can be recorded today."
            )
        plan = await self.plan(data, seller)
        q = plan.quote
        if q["problems"]:
            raise BusinessRuleError(
                "The bill cannot be completed yet.",
                details=[{"field": "lines", "issue": p} for p in q["problems"]],
            )
        approver: User | None = None
        if q["approval_needed"]:
            if data.approval is None:
                raise ApprovalRequiredError(
                    "A pharmacist or owner must approve this bill.",
                    details=[{"field": "approval", "issue": r} for r in q["approval_needed"]],
                )
            approver = await self.verify_approval(
                data.approval, client, "; ".join(q["approval_needed"])
            )

        total: Decimal = q["total"]
        if data.payment_method == "cash":
            if data.amount_received is None or data.amount_received < total:
                raise BusinessRuleError(
                    f"Cash received must be at least Rs {total}.",
                    details=[{"field": "amount_received", "issue": "less than total"}],
                )
            received, change = data.amount_received, _money(data.amount_received - total)
        else:
            received, change = total, Decimal(0)

        try:
            sale = Sale(
                business_date=on,
                cashier_id=seller.id,
                customer_name=data.customer_name or None,
                subtotal=q["subtotal"],
                line_discounts=q["line_discounts"],
                bill_discount=q["bill_discount"],
                total=total,
                payment_method=data.payment_method,
                amount_received=received,
                change_due=change,
                approved_by=approver.id if approver else None,
                lines=[],  # new collection: no lazy load in async code
            )
            self.session.add(sale)
            await self.session.flush()
            for p in plan.lines:
                line = SaleLine(
                    product_id=p.product.id,
                    description=product_label(p.product.brand_name, p.product.strength),
                    unit=p.unit,
                    qty=p.qty,
                    base_qty=p.base_qty,
                    unit_price=p.unit_price,
                    discount=p.discount,
                    line_total=p.line_total,
                    prescription=p.prescription,
                    batch_override_reason=p.batch_reason,
                    batches=[],
                )
                sale.lines.append(line)
                for batch, qty in p.allocations:
                    await ledger.move(
                        self.session,
                        batch_id=batch.id,
                        qty_delta=-qty,
                        type=ledger.COUNTER_SALE,
                        user_id=seller.id,
                        ref_type="sale",
                        ref_id=str(sale.id),
                    )
                    line.batches.append(SaleLineBatch(batch_id=batch.id, base_qty=qty))
            if data.hold_id is not None:
                hold = await self.session.get(HeldBill, data.hold_id)
                if hold is not None and hold.cashier_id == seller.id:
                    await self.session.delete(hold)
            await audit.record(
                self.session,
                action="sale.completed",
                entity="sale",
                entity_id=str(sale.id),
                actor_id=seller.id,
                after={
                    "total": str(total),
                    "lines": len(plan.lines),
                    "payment": data.payment_method,
                    "approved_by": approver.id if approver else None,
                },
                ip=client.ip,
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()  # sale and stock together, or neither (POS-11)
            raise
        return await self.get_sale(sale.id)

    # ---- reading ----------------------------------------------------------------------------

    async def get_sale(self, sale_id: int) -> Sale:
        sale = await self.session.scalar(
            select(Sale)
            .where(Sale.id == sale_id)
            .options(selectinload(Sale.lines).selectinload(SaleLine.batches))
            .execution_options(populate_existing=True)
        )
        if sale is None:
            raise NotFoundError("Receipt not found.")
        return sale

    async def list_sales(self, on: date, cashier_id: int | None, limit: int) -> Sequence[Sale]:
        stmt = select(Sale).where(Sale.business_date == on)
        if cashier_id is not None:
            stmt = stmt.where(Sale.cashier_id == cashier_id)
        rows = await self.session.scalars(stmt.order_by(Sale.created_at.desc()).limit(limit))
        return rows.all()

    async def refunded(self, sale_id: int) -> Decimal:
        total = await self.session.scalar(
            select(func.coalesce(func.sum(SaleReturn.refund_total), 0)).where(
                SaleReturn.sale_id == sale_id
            )
        )
        return Decimal(total or 0)

    # ---- held bills (REQ-POS-06) ------------------------------------------------------------

    async def holds(self, cashier: User) -> Sequence[HeldBill]:
        rows = await self.session.scalars(
            select(HeldBill)
            .where(HeldBill.cashier_id == cashier.id)
            .order_by(HeldBill.created_at.desc())
        )
        return rows.all()

    async def hold(self, cashier: User, label: str | None, cart: Cart) -> HeldBill:
        bill = HeldBill(cashier_id=cashier.id, label=label, cart=cart.model_dump(mode="json"))
        self.session.add(bill)
        await self.session.commit()
        return bill

    async def drop_hold(self, cashier: User, hold_id: int) -> None:
        bill = await self.session.get(HeldBill, hold_id)
        if bill is None or bill.cashier_id != cashier.id:
            raise NotFoundError("Held bill not found.")
        await self.session.delete(bill)
        await self.session.commit()

    # ---- returns (REQ-POS-09) ---------------------------------------------------------------

    async def create_return(
        self, sale_id: int, data: ReturnIn, actor: User, client: ClientInfo
    ) -> SaleReturn:
        on = today()
        if await self._day_closed(on):
            raise BusinessRuleError("Today's till has been closed. Record the return tomorrow.")
        sale = await self.get_sale(sale_id)
        lines = {line.id: line for line in sale.lines}
        net_base = sale.subtotal - sale.line_discounts
        products = {
            p.id: p
            for p in (
                await self.session.scalars(
                    select(Product).where(Product.id.in_({x.product_id for x in sale.lines}))
                )
            )
            .unique()
            .all()
        }

        plan: list[tuple[SaleLine, int, bool, Decimal]] = []
        controlled: list[str] = []
        for item in data.lines:
            line = lines.get(item.sale_line_id)
            if line is None:
                raise BusinessRuleError(f"Line {item.sale_line_id} is not on this receipt.")
            factor = line.base_qty // line.qty
            base = item.qty * factor
            already = sum(b.returned_qty for b in line.batches)
            if base > line.base_qty - already:
                left = (line.base_qty - already) // factor
                raise BusinessRuleError(
                    f"{line.description}: only {left} {line.unit} can still be returned.",
                    details=[{"field": "qty", "issue": f"at most {left}"}],
                )
            share = (sale.bill_discount * line.line_total / net_base) if net_base else Decimal(0)
            refund = _money((line.line_total - share) * base / line.base_qty)
            plan.append((line, base, item.resaleable, refund))
            if products[line.product_id].is_controlled:
                controlled.append(line.description)

        approver: User | None = None
        if controlled and not can_approve(actor):
            if data.approval is None:
                raise ApprovalRequiredError(
                    "Returning a controlled medicine needs a pharmacist's approval.",
                    details=[{"field": "approval", "issue": d} for d in controlled],
                )
            approver = await self.verify_approval(data.approval, client, "controlled return")

        try:
            ret = SaleReturn(
                sale_id=sale.id,
                business_date=on,
                created_by=actor.id,
                approved_by=approver.id if approver else None,
                reason=data.reason,
                refund_total=sum((r for *_, r in plan), Decimal(0)),
                lines=[],
            )
            self.session.add(ret)
            await self.session.flush()
            for line, base, resaleable, refund in plan:
                need = base
                # Back to the batches it came from, latest-allocated first.
                for alloc in reversed(line.batches):
                    take = min(need, alloc.base_qty - alloc.returned_qty)
                    if take <= 0:
                        continue
                    if resaleable:
                        await ledger.move(
                            self.session,
                            batch_id=alloc.batch_id,
                            qty_delta=take,
                            type=ledger.CUSTOMER_RETURN,
                            user_id=actor.id,
                            reason=data.reason,
                            ref_type="return",
                            ref_id=str(ret.id),
                        )
                    alloc.returned_qty += take
                    need -= take
                    if need == 0:
                        break
                ret.lines.append(
                    SaleReturnLine(
                        sale_line_id=line.id, base_qty=base, resaleable=resaleable, refund=refund
                    )
                )
            await audit.record(
                self.session,
                action="sale.returned",
                entity="sale",
                entity_id=str(sale.id),
                actor_id=actor.id,
                after={
                    "return_id": ret.id,
                    "refund": str(ret.refund_total),
                    "reason": data.reason,
                    "resaleable": [r for *_, r, _ in plan],
                },
                ip=client.ip,
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
        return ret

    # ---- daily closing (REQ-POS-10) ---------------------------------------------------------

    async def day_summary(self, on: date) -> dict[str, Any]:
        by_method = dict(
            (
                await self.session.execute(
                    select(Sale.payment_method, func.sum(Sale.total))
                    .where(Sale.business_date == on)
                    .group_by(Sale.payment_method)
                )
            ).all()
        )
        count = await self.session.scalar(
            select(func.count()).select_from(Sale).where(Sale.business_date == on)
        )
        refunds = Decimal(
            await self.session.scalar(
                select(func.coalesce(func.sum(SaleReturn.refund_total), 0)).where(
                    SaleReturn.business_date == on
                )
            )
            or 0
        )
        totals = {m: Decimal(by_method.get(m) or 0) for m in ("cash", "card", "wallet")}
        closing = await self.session.scalar(
            select(DayClosing).where(DayClosing.business_date == on)
        )
        return {
            "business_date": on,
            "sales_count": count or 0,
            "totals": totals,
            "refunds": refunds,
            "expected_cash": totals["cash"] - refunds,  # refunds are paid in cash
            "closed": closing is not None,
            "closing": None
            if closing is None
            else {
                "counted_cash": str(closing.counted_cash),
                "difference": str(closing.difference),
                "closed_at": closing.closed_at.isoformat(),
                "closed_by": closing.closed_by,
                "note": closing.note,
            },
        }

    async def close_day(
        self, actor: User, counted: Decimal, note: str | None, client: ClientInfo
    ) -> dict[str, Any]:
        on = today()
        summary = await self.day_summary(on)
        if summary["closed"]:
            raise BusinessRuleError("Today's till is already closed.")
        difference = _money(counted - summary["expected_cash"])
        closing = DayClosing(
            business_date=on,
            closed_by=actor.id,
            sales_count=summary["sales_count"],
            totals={k: str(v) for k, v in summary["totals"].items()}
            | {"refunds": str(summary["refunds"])},
            expected_cash=summary["expected_cash"],
            counted_cash=counted,
            difference=difference,
            note=note,
        )
        self.session.add(closing)
        await audit.record(
            self.session,
            action="pos.day_closed",
            entity="day_closing",
            entity_id=on.isoformat(),
            actor_id=actor.id,
            after={
                "expected_cash": str(summary["expected_cash"]),
                "counted_cash": str(counted),
                "difference": str(difference),
            },
            ip=client.ip,
        )
        await self.session.commit()
        return await self.day_summary(on)
