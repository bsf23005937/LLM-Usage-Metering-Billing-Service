from sqlalchemy.orm import Session

from app.db.models import StripeEvent, Subscription, Tenant
from tests.conftest import FREE_TENANT_ID


def test_forged_stripe_webhook_returns_400_and_changes_nothing(client, db_session: Session, monkeypatch) -> None:
    from app.features.billing import webhooks

    def reject_signature(payload: bytes, signature: str | None, secret: str):
        raise ValueError("bad signature")

    monkeypatch.setattr(webhooks, "construct_stripe_event", reject_signature)

    response = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "bad"})

    tenant = db_session.get(Tenant, FREE_TENANT_ID)
    assert response.status_code == 400
    assert tenant.plan.code == "free"
    assert db_session.query(StripeEvent).count() == 0


def test_completed_checkout_updates_plan_and_replayed_event_is_ignored(client, db_session: Session, monkeypatch) -> None:
    from app.features.billing import webhooks

    event = {
        "id": "evt_checkout_completed",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_test_123",
                "subscription": "sub_test_123",
                "metadata": {"tenant_id": FREE_TENANT_ID},
            }
        },
    }

    monkeypatch.setattr(webhooks, "construct_stripe_event", lambda payload, signature, secret: event)

    first = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})
    second = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})

    tenant = db_session.get(Tenant, FREE_TENANT_ID)
    assert first.status_code == 200
    assert first.json()["processed"] is True
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert tenant.plan.code == "pro"
    assert tenant.stripe_customer_id == "cus_test_123"
    assert db_session.query(StripeEvent).count() == 1


def test_subscription_updated_marks_past_due_without_downgrading_plan(client, db_session: Session, monkeypatch) -> None:
    from app.features.billing import webhooks

    checkout_event = {
        "id": "evt_checkout_for_update",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_test_456",
                "subscription": "sub_test_456",
                "metadata": {"tenant_id": FREE_TENANT_ID},
            }
        },
    }
    update_event = {
        "id": "evt_subscription_updated",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_test_456",
                "customer": "cus_test_456",
                "status": "past_due",
                "current_period_start": 1_700_000_000,
                "current_period_end": 1_702_592_000,
            }
        },
    }
    events = iter([checkout_event, update_event])
    monkeypatch.setattr(webhooks, "construct_stripe_event", lambda payload, signature, secret: next(events))

    client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})
    response = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})

    tenant = db_session.get(Tenant, FREE_TENANT_ID)
    subscription = db_session.query(Subscription).filter_by(stripe_subscription_id="sub_test_456").one()
    assert response.status_code == 200
    assert tenant.plan.code == "pro"
    assert tenant.billing_status == "past_due"
    assert subscription.status == "past_due"


def test_subscription_deleted_downgrades_tenant_to_free(client, db_session: Session, monkeypatch) -> None:
    from app.features.billing import webhooks

    checkout_event = {
        "id": "evt_checkout_for_delete",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_test_789",
                "subscription": "sub_test_789",
                "metadata": {"tenant_id": FREE_TENANT_ID},
            }
        },
    }
    delete_event = {
        "id": "evt_subscription_deleted",
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_test_789", "customer": "cus_test_789"}},
    }
    events = iter([checkout_event, delete_event])
    monkeypatch.setattr(webhooks, "construct_stripe_event", lambda payload, signature, secret: next(events))

    client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})
    response = client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "valid"})

    tenant = db_session.get(Tenant, FREE_TENANT_ID)
    subscription = db_session.query(Subscription).filter_by(stripe_subscription_id="sub_test_789").one()
    assert response.status_code == 200
    assert tenant.plan.code == "free"
    assert tenant.billing_status == "active"
    assert subscription.status == "canceled"
