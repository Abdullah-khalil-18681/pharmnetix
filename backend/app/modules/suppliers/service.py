from collections.abc import Sequence
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.service import ClientInfo
from app.modules.suppliers.models import Supplier
from app.modules.suppliers.schemas import SupplierIn, SupplierUpdate

FIELDS = (
    "name", "contact_person", "phone", "email", "address", "payment_terms",
    "lead_time_days", "notes", "is_active",
)  # fmt: skip
REQUIRED = {"name", "lead_time_days", "is_active"}


def snapshot(s: Supplier) -> dict[str, Any]:
    return {f: getattr(s, f) for f in FIELDS}


class SupplierService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def search(
        self, q: str | None, status: Literal["all", "active", "inactive"]
    ) -> Sequence[Supplier]:
        stmt = select(Supplier).order_by(Supplier.name)
        if status != "all":
            stmt = stmt.where(Supplier.is_active.is_(status == "active"))
        if q and q.strip():
            like = f"%{q.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Supplier.name).like(like),
                    func.lower(Supplier.contact_person).like(like),
                    Supplier.phone.like(like),
                )
            )
        return (await self.session.scalars(stmt)).all()

    async def get(self, supplier_id: int) -> Supplier:
        supplier = await self.session.get(Supplier, supplier_id)
        if supplier is None:
            raise NotFoundError("Supplier not found.")
        return supplier

    async def create(self, actor: User, data: SupplierIn, client: ClientInfo) -> Supplier:
        await self._check_name(data.name, exclude_id=None)
        supplier = Supplier(**data.model_dump())
        self.session.add(supplier)
        await self.session.flush()
        await audit.record(
            self.session,
            action="supplier.created",
            entity="supplier",
            entity_id=str(supplier.id),
            actor_id=actor.id,
            after=snapshot(supplier),
            ip=client.ip,
        )
        await self.session.commit()
        return supplier

    async def update(
        self, actor: User, supplier_id: int, data: SupplierUpdate, client: ClientInfo
    ) -> Supplier:
        supplier = await self.get(supplier_id)
        before = snapshot(supplier)
        for f in data.model_fields_set:
            value = getattr(data, f)
            if value is None and f in REQUIRED:
                raise BusinessRuleError(f"{f.replace('_', ' ').capitalize()} cannot be empty.")
            if f == "name" and value != supplier.name:
                await self._check_name(value, exclude_id=supplier.id)
            setattr(supplier, f, value)
        after = snapshot(supplier)
        if after != before:
            await audit.record(
                self.session,
                action="supplier.updated",
                entity="supplier",
                entity_id=str(supplier.id),
                actor_id=actor.id,
                before=before,
                after=after,
                ip=client.ip,
            )
        await self.session.commit()
        await self.session.refresh(supplier)
        return supplier

    async def _check_name(self, name: str, exclude_id: int | None) -> None:
        stmt = select(Supplier.id).where(func.lower(Supplier.name) == name.lower())
        if exclude_id is not None:
            stmt = stmt.where(Supplier.id != exclude_id)
        if await self.session.scalar(stmt):
            raise ConflictError("A supplier with that name already exists.")
