from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Plan, StripeEvent, Subscription, Tenant
from app.db.session import get_db
from app.features.billing.stripe_service import construct_stripe_event

router = APIRouter(tags=["stripe-webhooks"])


def _timestamp_to_datetime(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _pro_plan(db: Session) -> Plan:
    plan = db.query(Plan).filter_by(code="pro").one_or_none()
    if plan is None:
        raise RuntimeError("Pro plan is not seeded")
    return plan


def _free_plan(db: Session) -> Plan:
    plan = db.query(Plan).filter_by(code="free").one_or_none()
    if plan is None:
        raise RuntimeError("Free plan is not seeded")
    return plan


def _find_tenant_from_object(db: Session, stripe_object: dict[str, Any]) -> Tenant | None:
    metadata = stripe_object.get("metadata") or {}
    tenant_id = metadata.get("tenant_id") or stripe_object.get("client_reference_id")
    if tenant_id:
        return db.get(Tenant, tenant_id)

    subscription_id = stripe_object.get("subscription") or stripe_object.get("id")
    if subscription_id:
        subscription = (
            db.query(Subscription)
            .filter_by(stripe_subscription_id=subscription_id)
            .one_or_none()
        )
        if subscription is not None:
            return subscription.tenant
    return None


def _upsert_subscription(
    db: Session,
    *,
    tenant: Tenant,
    plan: Plan,
    stripe_subscription_id: str | None,
    stripe_checkout_session_id: str | None = None,
    status: str,
    current_period_start: datetime | None = None,
    current_period_end: datetime | None = None,
) -> None:
    subscription = None
    if stripe_subscription_id:
        subscription = (
            db.query(Subscription)
            .filter_by(stripe_subscription_id=stripe_subscription_id)
            .one_or_none()
        )
    if subscription is None and stripe_checkout_session_id:
        subscription = (
            db.query(Subscription)
            .filter_by(stripe_checkout_session_id=stripe_checkout_session_id)
            .one_or_none()
        )
    if subscription is None:
        subscription = Subscription(tenant_id=tenant.id, plan_id=plan.id)
        db.add(subscription)

    subscription.plan_id = plan.id
    subscription.stripe_subscription_id = stripe_subscription_id or subscription.stripe_subscription_id
    subscription.stripe_checkout_session_id = (
        stripe_checkout_session_id or subscription.stripe_checkout_session_id
    )
    subscription.status = status
    subscription.current_period_start = current_period_start
    subscription.current_period_end = current_period_end


def _handle_checkout_completed(db: Session, stripe_object: dict[str, Any]) -> None:
    tenant = _find_tenant_from_object(db, stripe_object)
    if tenant is None:
        return
    pro = _pro_plan(db)
    tenant.plan_id = pro.id
    tenant.billing_status = "active"
    tenant.stripe_customer_id = stripe_object.get("customer") or tenant.stripe_customer_id
    _upsert_subscription(
        db,
        tenant=tenant,
        plan=pro,
        stripe_subscription_id=stripe_object.get("subscription"),
        stripe_checkout_session_id=stripe_object.get("id"),
        status="active",
    )


def _handle_subscription_updated(db: Session, stripe_object: dict[str, Any]) -> None:
    tenant = _find_tenant_from_object(db, stripe_object)
    if tenant is None:
        return

    status = stripe_object.get("status") or "unknown"
    pro = _pro_plan(db)
    tenant.stripe_customer_id = stripe_object.get("customer") or tenant.stripe_customer_id
    tenant.billing_status = "active" if status in {"active", "trialing"} else status
    if status in {"active", "trialing"}:
        tenant.plan_id = pro.id
    _upsert_subscription(
        db,
        tenant=tenant,
        plan=pro,
        stripe_subscription_id=stripe_object.get("id"),
        status=status,
        current_period_start=_timestamp_to_datetime(stripe_object.get("current_period_start")),
        current_period_end=_timestamp_to_datetime(stripe_object.get("current_period_end")),
    )


def _handle_subscription_deleted(db: Session, stripe_object: dict[str, Any]) -> None:
    tenant = _find_tenant_from_object(db, stripe_object)
    if tenant is None:
        return

    free = _free_plan(db)
    tenant.plan_id = free.id
    tenant.billing_status = "active"
    subscription = (
        db.query(Subscription)
        .filter_by(stripe_subscription_id=stripe_object.get("id"))
        .one_or_none()
    )
    if subscription is not None:
        subscription.status = "canceled"


def process_stripe_event(db: Session, event: dict[str, Any]) -> bool:
    event_id = event["id"]
    if db.get(StripeEvent, event_id) is not None:
        return False

    event_type = event.get("type")
    stripe_object = (event.get("data") or {}).get("object") or {}

    if event_type == "checkout.session.completed":
        _handle_checkout_completed(db, stripe_object)
    elif event_type == "customer.subscription.updated":
        _handle_subscription_updated(db, stripe_object)
    elif event_type == "customer.subscription.deleted":
        _handle_subscription_deleted(db, stripe_object)

    db.add(StripeEvent(id=event_id, event_type=event_type or "unknown"))
    db.commit()
    return True


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    payload = await request.body()
    signature = request.headers.get("stripe-signature")

    try:
        event = construct_stripe_event(payload, signature, settings.stripe_webhook_secret)
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"received": False, "error": {"code": "invalid_signature"}},
        )

    processed = process_stripe_event(db, event)
    return JSONResponse(
        status_code=200,
        content={"received": True, "processed": processed, "duplicate": not processed},
    )
