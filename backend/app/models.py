"""Model registry: import every module's models here so Alembic autogenerate can see them."""

from app.core.db import Base
from app.modules.audit import models as audit_models
from app.modules.auth import models as auth_models

__all__ = ["Base", "audit_models", "auth_models"]
