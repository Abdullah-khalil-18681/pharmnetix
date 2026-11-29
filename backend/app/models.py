"""Model registry: import every module's models here so Alembic autogenerate can see them."""

from app.core.db import Base
from app.modules.audit import models as audit_models
from app.modules.auth import models as auth_models
from app.modules.catalogue import models as catalogue_models
from app.modules.inventory import models as inventory_models
from app.modules.invoices import models as invoice_models
from app.modules.pos import models as pos_models
from app.modules.settings import models as settings_models
from app.modules.suppliers import models as supplier_models

__all__ = [
    "Base",
    "audit_models",
    "auth_models",
    "catalogue_models",
    "inventory_models",
    "invoice_models",
    "pos_models",
    "settings_models",
    "supplier_models",
]
