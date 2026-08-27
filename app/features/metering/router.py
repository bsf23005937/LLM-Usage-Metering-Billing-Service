from __future__ import annotations

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.features.metering.schemas import GenerateRequest
from app.features.metering.service import record_generate_usage, usage_summary

router = APIRouter(prefix="/api/v1", tags=["metering"])


@router.post("/generate")
def generate(
    payload: GenerateRequest,
    tenant_id: str = Header(..., alias="X-Tenant-ID"),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    status_code, body = record_generate_usage(
        db,
        tenant_id=tenant_id,
        idempotency_key=idempotency_key,
        payload=payload,
    )
    return JSONResponse(status_code=status_code, content=body)


@router.get("/usage")
def get_usage(
    tenant_id: str = Header(..., alias="X-Tenant-ID"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return usage_summary(db, tenant_id)
