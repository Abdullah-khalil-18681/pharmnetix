"""Versioned API router: every module's router is mounted here under /api/v1."""

from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.auth.router import auth_router, roles_router, users_router
from app.modules.catalogue.router import router as catalogue_router
from app.modules.inventory.router import router as inventory_router
from app.modules.invoices.router import router as invoices_router
from app.modules.pos.router import router as pos_router
from app.modules.settings.router import router as settings_router
from app.modules.suppliers.router import router as suppliers_router
from app.modules.system.router import router as system_router

api_router = APIRouter()
api_router.include_router(system_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(roles_router)
api_router.include_router(audit_router)
api_router.include_router(settings_router)
api_router.include_router(catalogue_router)
api_router.include_router(suppliers_router)
api_router.include_router(inventory_router)
api_router.include_router(invoices_router)
api_router.include_router(pos_router)
