from datetime import date

from sqlalchemy.orm import Session

from app.db.models import IdempotencyRecord, MonthlyUsageCounter, UsageEvent
from tests.conftest import FREE_TENANT_ID, OTHER_TENANT_ID, PAST_DUE_TENANT_ID


def generation_payload(**overrides: int) -> dict[str, int]:
    payload = {
        "input_tokens": 100,
        "cached_input_tokens": 50,
        "output_tokens": 25,
        "reasoning_tokens": 10,
    }
    payload.update(overrides)
    return payload


def post_generate(client, tenant_id: str, key: str, payload: dict[str, int] | None = None):
    return client.post(
        "/api/v1/generate",
        headers={"X-Tenant-ID": tenant_id, "Idempotency-Key": key},
        json=payload or generation_payload(),
    )


def test_same_idempotency_key_creates_one_usage_event_and_mirrors_response(client, db_session: Session) -> None:
    first = post_generate(client, FREE_TENANT_ID, "retry-safe-1")
    second = post_generate(client, FREE_TENANT_ID, "retry-safe-1")

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    assert db_session.query(UsageEvent).count() == 1
    assert db_session.query(IdempotencyRecord).count() == 1


def test_reusing_idempotency_key_with_different_body_is_rejected(client, db_session: Session) -> None:
    first = post_generate(client, FREE_TENANT_ID, "same-key")
    conflict = post_generate(client, FREE_TENANT_ID, "same-key", generation_payload(output_tokens=99))

    assert first.status_code == 200
    assert conflict.status_code == 409
    assert "different request body" in conflict.json()["detail"]
    assert db_session.query(UsageEvent).count() == 1


def test_quota_boundary_allows_last_call_and_rejects_next(client, db_session: Session) -> None:
    db_session.add(
        MonthlyUsageCounter(
            tenant_id=FREE_TENANT_ID,
            month_start=date.today().replace(day=1),
            api_calls_used=999,
            ai_tokens_used=0,
            cost_micro_usd=0,
        )
    )
    db_session.commit()

    allowed = post_generate(client, FREE_TENANT_ID, "boundary-allowed", generation_payload(input_tokens=0, cached_input_tokens=0, output_tokens=0, reasoning_tokens=0))
    blocked = post_generate(client, FREE_TENANT_ID, "boundary-blocked", generation_payload(input_tokens=0, cached_input_tokens=0, output_tokens=0, reasoning_tokens=0))

    assert allowed.status_code == 200
    assert allowed.json()["quota"]["api_calls"]["used"] == 1000
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "usage_quota_exceeded"


def test_inactive_paid_subscription_returns_payment_required(client, db_session: Session) -> None:
    response = post_generate(client, PAST_DUE_TENANT_ID, "past-due-1")

    assert response.status_code == 402
    assert response.json()["error"]["code"] == "payment_required"
    assert db_session.query(UsageEvent).count() == 0


def test_negative_token_validation_returns_clean_4xx(client) -> None:
    response = post_generate(client, FREE_TENANT_ID, "bad-input", generation_payload(input_tokens=-1))

    assert response.status_code == 422


def test_usage_is_isolated_by_tenant(client) -> None:
    post_generate(client, FREE_TENANT_ID, "tenant-a")

    first = client.get("/api/v1/usage", headers={"X-Tenant-ID": FREE_TENANT_ID})
    second = client.get("/api/v1/usage", headers={"X-Tenant-ID": OTHER_TENANT_ID})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["usage"]["api_calls"]["used"] == 1
    assert second.json()["usage"]["api_calls"]["used"] == 0
