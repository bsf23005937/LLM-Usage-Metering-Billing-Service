from __future__ import annotations

from fastapi import HTTPException

from app.core.config import Settings
from app.db.models import Tenant


def _stripe_module():
    try:
        import stripe
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail="Stripe SDK is not installed. Install requirements.txt before using billing endpoints.",
        ) from exc
    return stripe


def ensure_test_mode(secret_key: str) -> None:
    if not secret_key.startswith("sk_test_"):
        raise HTTPException(status_code=400, detail="Only Stripe test-mode keys are allowed")


def create_checkout_session(tenant: Tenant, settings: Settings) -> dict[str, str]:
    ensure_test_mode(settings.stripe_secret_key)
    if settings.stripe_pro_price_id == "price_replace_me":
        raise HTTPException(status_code=503, detail="STRIPE_PRO_PRICE_ID is not configured")

    stripe = _stripe_module()
    stripe.api_key = settings.stripe_secret_key
    checkout_session = stripe.checkout.Session.create(
        mode="subscription",
        customer=tenant.stripe_customer_id,
        client_reference_id=tenant.id,
        line_items=[{"price": settings.stripe_pro_price_id, "quantity": 1}],
        success_url=settings.stripe_success_url,
        cancel_url=settings.stripe_cancel_url,
        metadata={"tenant_id": tenant.id},
        subscription_data={"metadata": {"tenant_id": tenant.id}},
    )
    return {"checkout_url": checkout_session.url, "session_id": checkout_session.id}


def construct_stripe_event(payload: bytes, signature: str | None, webhook_secret: str):
    stripe = _stripe_module()
    return stripe.Webhook.construct_event(payload, signature, webhook_secret)
