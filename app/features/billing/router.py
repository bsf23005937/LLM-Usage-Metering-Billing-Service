from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Tenant
from app.db.session import get_db
from app.features.billing.stripe_service import create_checkout_session

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])


@router.post("/checkout")
def checkout(
    tenant_id: str = Header(..., alias="X-Tenant-ID"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return create_checkout_session(tenant, settings)
