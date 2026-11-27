"""Model registry: import every module's models here so Alembic autogenerate can see them.

Add one line per module as it gains tables, e.g.:
    from app.modules.auth import models as auth_models  # noqa: F401
"""

from app.core.db import Base

__all__ = ["Base"]
