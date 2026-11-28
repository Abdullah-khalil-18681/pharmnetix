from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from app.core.schemas import Page
from app.modules.auth.deps import ClientDep, CurrentUser, SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.catalogue import importer
from app.modules.catalogue.models import MedicineInfo
from app.modules.catalogue.schemas import (
    DOSAGE_FORMS,
    CatalogueMeta,
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    ImportReport,
    InfoIn,
    InfoOut,
    PriceChangeOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
)
from app.modules.catalogue.service import CatalogueService, Status

Editor = Annotated[User, Depends(require_permission(P.CATALOGUE_EDIT))]
Verifier = Annotated[User, Depends(require_permission(P.CATALOGUE_VERIFY_INFO))]


def get_service(session: SessionDep) -> CatalogueService:
    return CatalogueService(session)


ServiceDep = Annotated[CatalogueService, Depends(get_service)]

router = APIRouter(tags=["catalogue"])


@router.get("/products/meta", response_model=CatalogueMeta)
async def catalogue_meta(_: CurrentUser) -> CatalogueMeta:
    return CatalogueMeta(dosage_forms=list(DOSAGE_FORMS))


@router.get("/products", response_model=Page[ProductOut])
async def search_products(
    _: CurrentUser,
    svc: ServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: int | None = None,
    status: Status = "all",
    controlled: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ProductOut]:
    """Any signed-in staff member may read the catalogue (the counter needs it)."""
    rows, total = await svc.search(
        q=q,
        category_id=category_id,
        status=status,
        controlled=controlled,
        limit=limit,
        offset=offset,
    )
    return Page[ProductOut](
        items=[ProductOut.from_product(p) for p in rows], total=total, limit=limit, offset=offset
    )


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(
    body: ProductCreate, actor: Editor, svc: ServiceDep, client: ClientDep
) -> ProductOut:
    return ProductOut.from_product(await svc.create(actor, body, client))


@router.post("/products/import", response_model=ImportReport)
async def import_products(
    actor: Editor,
    session: SessionDep,
    client: ClientDep,
    file: Annotated[UploadFile, File(description="CSV file in the template format")],
    dry_run: bool = True,
) -> ImportReport:
    raw = await file.read(importer.MAX_BYTES + 1)
    return await importer.import_products(session, actor, raw, dry_run=dry_run, client=client)


@router.get("/products/{product_id}", response_model=ProductOut)
async def get_product(product_id: int, _: CurrentUser, svc: ServiceDep) -> ProductOut:
    return ProductOut.from_product(await svc.get(product_id))


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: int, body: ProductUpdate, actor: Editor, svc: ServiceDep, client: ClientDep
) -> ProductOut:
    return ProductOut.from_product(await svc.update(actor, product_id, body, client))


@router.get("/products/{product_id}/price-history", response_model=list[PriceChangeOut])
async def price_history(product_id: int, _: CurrentUser, svc: ServiceDep) -> list[PriceChangeOut]:
    return [
        PriceChangeOut(
            field=c.field,
            old_value=c.old_value,
            new_value=c.new_value,
            changed_by=c.changer.full_name if c.changer else None,
            changed_at=c.changed_at,
        )
        for c in await svc.price_history(product_id)
    ]


def _info_out(info: MedicineInfo) -> InfoOut:
    return InfoOut(
        general_use=info.general_use,
        storage=info.storage,
        warnings=info.warnings,
        updated_at=info.updated_at,
        verified=info.verified_at is not None,
        verified_by=info.verifier.full_name if info.verifier else None,
        verified_at=info.verified_at,
    )


@router.get("/products/{product_id}/info", response_model=InfoOut | None)
async def get_info(product_id: int, _: CurrentUser, svc: ServiceDep) -> InfoOut | None:
    product = await svc.get(product_id)
    return _info_out(product.info) if product.info else None


@router.put("/products/{product_id}/info", response_model=InfoOut)
async def set_info(
    product_id: int, body: InfoIn, actor: Editor, svc: ServiceDep, client: ClientDep
) -> InfoOut:
    return _info_out(await svc.set_info(actor, product_id, body, client))


@router.post("/products/{product_id}/info/verify", response_model=InfoOut)
async def verify_info(
    product_id: int, actor: Verifier, svc: ServiceDep, client: ClientDep
) -> InfoOut:
    return _info_out(await svc.verify_info(actor, product_id, client))


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(
    _: CurrentUser, svc: ServiceDep, include_inactive: bool = False
) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in await svc.list_categories(include_inactive)]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    body: CategoryIn, actor: Editor, svc: ServiceDep, client: ClientDep
) -> CategoryOut:
    return CategoryOut.model_validate(await svc.create_category(actor, body, client))


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: int, body: CategoryUpdate, actor: Editor, svc: ServiceDep, client: ClientDep
) -> CategoryOut:
    return CategoryOut.model_validate(await svc.update_category(actor, category_id, body, client))
