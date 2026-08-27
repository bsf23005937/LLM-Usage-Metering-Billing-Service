from datetime import date

from sqlalchemy.orm import Session

from app.db.models import MonthlyUsageCounter
from app.features.jobs import service as jobs_service
from tests.conftest import FREE_TENANT_ID
from tests.test_metering import generation_payload, post_generate


def test_reconciliation_job_endpoint_uses_standalone_runner(client, db_session: Session, monkeypatch) -> None:
    from app.features.jobs import worker

    post_generate(client, FREE_TENANT_ID, "job-input", generation_payload(input_tokens=10, cached_input_tokens=0, output_tokens=0, reasoning_tokens=0))
    counter = (
        db_session.query(MonthlyUsageCounter)
        .filter_by(tenant_id=FREE_TENANT_ID, month_start=date.today().replace(day=1))
        .one()
    )
    counter.api_calls_used = 0
    counter.ai_tokens_used = 0
    counter.cost_micro_usd = 0
    db_session.commit()

    def run_in_test_session(job_id: int) -> None:
        jobs_service.run_usage_reconciliation(db_session, job_id)

    monkeypatch.setattr(worker, "run_usage_reconciliation_in_new_session", run_in_test_session)

    response = client.post("/api/v1/jobs/reconcile-usage")
    db_session.refresh(counter)

    assert response.status_code == 202
    assert counter.api_calls_used == 1
    assert counter.ai_tokens_used == 10
    assert counter.cost_micro_usd > 0


def test_reconciliation_job_retries_transient_failure(db_session: Session, monkeypatch) -> None:
    attempts = {"count": 0}
    original_reconcile = jobs_service._reconcile_usage_counters

    def flaky_reconcile(db: Session) -> None:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient database problem")
        original_reconcile(db)

    monkeypatch.setattr(jobs_service, "_reconcile_usage_counters", flaky_reconcile)

    job = jobs_service.enqueue_reconciliation_job(db_session)
    jobs_service.run_usage_reconciliation(db_session, job.id, max_attempts=2)
    db_session.refresh(job)

    assert attempts["count"] == 2
    assert job.attempts == 2
    assert job.status == "succeeded"
    assert job.last_error is None
