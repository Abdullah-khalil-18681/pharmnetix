from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from app.modules.auth.deps import ClientDep, SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.suppliers.schemas import SupplierIn, SupplierOut, SupplierUpdate
from app.modules.suppliers.service import SupplierService

router = APIRouter(prefix="/suppliers", tags=["suppliers"])
Manager = Annotated[User, Depends(require_permission(P.SUPPLIERS_MANAGE))]


def get_service(session: SessionDep) -> SupplierService:
    return SupplierService(session)


ServiceDep = Annotated[SupplierService, Depends(get_service)]


@router.get("", response_model=list[SupplierOut])
async def list_suppliers(
    _: Manager,
    svc: ServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: Literal["all", "active", "inactive"] = "all",
) -> list[SupplierOut]:
    return [SupplierOut.model_validate(s) for s in await svc.search(q, status)]


@router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
async def create_supplier(
    body: SupplierIn, actor: Manager, svc: ServiceDep, client: ClientDep
) -> SupplierOut:
    return SupplierOut.model_validate(await svc.create(actor, body, client))


@router.get("/{supplier_id}", response_model=SupplierOut)
async def get_supplier(supplier_id: int, _: Manager, svc: ServiceDep) -> SupplierOut:
    return SupplierOut.model_validate(await svc.get(supplier_id))


@router.patch("/{supplier_id}", response_model=SupplierOut)
async def update_supplier(
    supplier_id: int, body: SupplierUpdate, actor: Manager, svc: ServiceDep, client: ClientDep
) -> SupplierOut:
    return SupplierOut.model_validate(await svc.update(actor, supplier_id, body, client))
