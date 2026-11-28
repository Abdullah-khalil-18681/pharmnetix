"""Versioned API router: every module's router is mounted here under /api/v1."""

from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.auth.router import auth_router, roles_router, users_router
from app.modules.system.router import router as system_router

api_router = APIRouter()
api_router.include_router(system_router)
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(roles_router)
api_router.include_router(audit_router)
