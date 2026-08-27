from __future__ import annotations

import hashlib
import json
from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import IdempotencyRecord, MonthlyUsageCounter, Tenant, UsageEvent
from app.features.billing.pricing import calculate_generation_cost, micro_usd_to_usd
from app.features.metering.schemas import GenerateRequest

PAYMENT_REQUIRED_STATUSES = {"past_due", "unpaid", "incomplete", "incomplete_expired"}


def current_month_start() -> date:
    today = date.today()
    return today.replace(day=1)


def request_hash(payload: GenerateRequest) -> str:
    body = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _tenant_or_404(db: Session, tenant_id: str) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


def _get_or_create_counter(db: Session, tenant_id: str, month_start: date) -> MonthlyUsageCounter:
    counter = (
        db.query(MonthlyUsageCounter)
        .filter_by(tenant_id=tenant_id, month_start=month_start)
        .with_for_update()
        .one_or_none()
    )
    if counter is None:
        counter = MonthlyUsageCounter(
            tenant_id=tenant_id,
            month_start=month_start,
            api_calls_used=0,
            ai_tokens_used=0,
            cost_micro_usd=0,
        )
        db.add(counter)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            counter = (
                db.query(MonthlyUsageCounter)
                .filter_by(tenant_id=tenant_id, month_start=month_start)
                .with_for_update()
                .one()
            )
    return counter


def _commit_or_recover_idempotency(
    db: Session,
    *,
    tenant_id: str,
    idempotency_key: str,
    request_hash_value: str,
) -> tuple[int, dict[str, object]] | None:
    try:
        db.commit()
        return None
    except IntegrityError:
        db.rollback()
        recovered = (
            db.query(IdempotencyRecord)
            .filter_by(tenant_id=tenant_id, idempotency_key=idempotency_key)
            .one_or_none()
        )
        if recovered is not None and recovered.request_hash == request_hash_value:
            return recovered.status_code, recovered.response_body
        raise HTTPException(
            status_code=409,
            detail="Idempotency key reused with a different request body",
        ) from None


def quota_summary(counter: MonthlyUsageCounter | None, tenant: Tenant) -> dict[str, dict[str, int]]:
    api_used = counter.api_calls_used if counter else 0
    token_used = counter.ai_tokens_used if counter else 0
    return {
        "api_calls": {
            "used": api_used,
            "limit": tenant.plan.api_call_limit_month,
            "remaining": max(tenant.plan.api_call_limit_month - api_used, 0),
        },
        "ai_tokens": {
            "used": token_used,
            "limit": tenant.plan.ai_token_limit_month,
            "remaining": max(tenant.plan.ai_token_limit_month - token_used, 0),
        },
    }


def usage_summary(db: Session, tenant_id: str) -> dict[str, object]:
    tenant = _tenant_or_404(db, tenant_id)
    month_start = current_month_start()
    counter = (
        db.query(MonthlyUsageCounter)
        .filter_by(tenant_id=tenant_id, month_start=month_start)
        .one_or_none()
    )
    cost_micro_usd = counter.cost_micro_usd if counter else 0
    return {
        "tenant_id": tenant.id,
        "plan": {
            "code": tenant.plan.code,
            "name": tenant.plan.name,
            "billing_status": tenant.billing_status,
        },
        "month_start": month_start.isoformat(),
        "usage": quota_summary(counter, tenant),
        "cost": {
            "total_micro_usd": cost_micro_usd,
            "total_usd": micro_usd_to_usd(cost_micro_usd),
        },
    }


def record_generate_usage(
    db: Session,
    *,
    tenant_id: str,
    idempotency_key: str,
    payload: GenerateRequest,
) -> tuple[int, dict[str, object]]:
    key = idempotency_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")

    hashed_request = request_hash(payload)
    existing = (
        db.query(IdempotencyRecord)
        .filter_by(tenant_id=tenant_id, idempotency_key=key)
        .one_or_none()
    )
    if existing is not None:
        if existing.request_hash != hashed_request:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key reused with a different request body",
            )
        return existing.status_code, existing.response_body

    tenant = _tenant_or_404(db, tenant_id)
    month_start = current_month_start()
    counter = _get_or_create_counter(db, tenant_id, month_start)

    if tenant.plan.code == "pro" and tenant.billing_status in PAYMENT_REQUIRED_STATUSES:
        body = {
            "error": {
                "code": "payment_required",
                "message": "The tenant's paid subscription is not active. Update payment or downgrade to Free.",
                "details": [{"billing_status": tenant.billing_status}],
            }
        }
        db.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                idempotency_key=key,
                request_hash=hashed_request,
                status_code=402,
                response_body=body,
            )
        )
        recovered = _commit_or_recover_idempotency(
            db,
            tenant_id=tenant_id,
            idempotency_key=key,
            request_hash_value=hashed_request,
        )
        if recovered is not None:
            return recovered
        return 402, body

    requested_api_calls = 1
    requested_ai_tokens = payload.ai_tokens
    quota_errors: list[dict[str, int | str]] = []
    if counter.api_calls_used + requested_api_calls > tenant.plan.api_call_limit_month:
        quota_errors.append(
            {
                "usage_type": "api_calls",
                "used": counter.api_calls_used,
                "requested": requested_api_calls,
                "limit": tenant.plan.api_call_limit_month,
            }
        )
    if counter.ai_tokens_used + requested_ai_tokens > tenant.plan.ai_token_limit_month:
        quota_errors.append(
            {
                "usage_type": "ai_tokens",
                "used": counter.ai_tokens_used,
                "requested": requested_ai_tokens,
                "limit": tenant.plan.ai_token_limit_month,
            }
        )

    if quota_errors:
        body = {
            "error": {
                "code": "usage_quota_exceeded",
                "message": "Usage quota exceeded for this tenant and plan.",
                "details": quota_errors,
            },
            "quota": quota_summary(counter, tenant),
        }
        db.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                idempotency_key=key,
                request_hash=hashed_request,
                status_code=429,
                response_body=body,
            )
        )
        recovered = _commit_or_recover_idempotency(
            db,
            tenant_id=tenant_id,
            idempotency_key=key,
            request_hash_value=hashed_request,
        )
        if recovered is not None:
            return recovered
        return 429, body

    pricing = calculate_generation_cost(
        api_calls=requested_api_calls,
        input_tokens=payload.input_tokens,
        cached_input_tokens=payload.cached_input_tokens,
        output_tokens=payload.output_tokens,
        reasoning_tokens=payload.reasoning_tokens,
    )

    event = UsageEvent(
        id=str(uuid4()),
        tenant_id=tenant_id,
        idempotency_key=key,
        api_calls=requested_api_calls,
        input_tokens=payload.input_tokens,
        cached_input_tokens=payload.cached_input_tokens,
        output_tokens=payload.output_tokens,
        reasoning_tokens=payload.reasoning_tokens,
        ai_tokens=requested_ai_tokens,
        cost_micro_usd=pricing.total_cost_micro_usd,
        month_start=month_start,
        metadata_json={"endpoint": "POST /api/v1/generate"},
    )
    db.add(event)

    counter.api_calls_used += requested_api_calls
    counter.ai_tokens_used += requested_ai_tokens
    counter.cost_micro_usd += pricing.total_cost_micro_usd

    body = {
        "accepted": True,
        "tenant_id": tenant.id,
        "usage_event_id": event.id,
        "request": {
            "idempotency_key": key,
            "api_calls": requested_api_calls,
            "ai_tokens": requested_ai_tokens,
            "input_tokens": payload.input_tokens,
            "cached_input_tokens": payload.cached_input_tokens,
            "output_tokens": payload.output_tokens,
            "reasoning_tokens": payload.reasoning_tokens,
        },
        "quota": quota_summary(counter, tenant),
        "cost": pricing.as_response(),
    }
    db.add(
        IdempotencyRecord(
            tenant_id=tenant_id,
            idempotency_key=key,
            request_hash=hashed_request,
            status_code=200,
            response_body=body,
        )
    )
    recovered = _commit_or_recover_idempotency(
        db,
        tenant_id=tenant_id,
        idempotency_key=key,
        request_hash_value=hashed_request,
    )
    if recovered is not None:
        return recovered
    return 200, body
