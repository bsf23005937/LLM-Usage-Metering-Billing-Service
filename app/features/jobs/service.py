from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import BackgroundJob, MonthlyUsageCounter, UsageEvent

logger = logging.getLogger(__name__)


@dataclass
class UsageAggregate:
    api_calls_used: int = 0
    ai_tokens_used: int = 0
    cost_micro_usd: int = 0


def enqueue_reconciliation_job(db: Session) -> BackgroundJob:
    job = BackgroundJob(job_type="usage_reconciliation", status="pending", attempts=0, payload={})
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _get_or_create_counter(db: Session, tenant_id: str, month_start: date) -> MonthlyUsageCounter:
    counter = (
        db.query(MonthlyUsageCounter)
        .filter_by(tenant_id=tenant_id, month_start=month_start)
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
        db.flush()
    return counter


def _reconcile_usage_counters(db: Session) -> None:
    aggregates: dict[tuple[str, date], UsageAggregate] = defaultdict(UsageAggregate)
    for event in db.query(UsageEvent).all():
        aggregate = aggregates[(event.tenant_id, event.month_start)]
        aggregate.api_calls_used += event.api_calls
        aggregate.ai_tokens_used += event.ai_tokens
        aggregate.cost_micro_usd += event.cost_micro_usd

    for (tenant_id, month_start), aggregate in aggregates.items():
        counter = _get_or_create_counter(db, tenant_id, month_start)
        counter.api_calls_used = aggregate.api_calls_used
        counter.ai_tokens_used = aggregate.ai_tokens_used
        counter.cost_micro_usd = aggregate.cost_micro_usd


def run_usage_reconciliation(db: Session, job_id: int, *, max_attempts: int = 3) -> None:
    last_error: Exception | None = None

    for _ in range(max_attempts):
        job = db.get(BackgroundJob, job_id)
        if job is None:
            raise ValueError(f"Background job {job_id} not found")

        job.status = "running"
        job.attempts += 1
        job.last_error = None
        db.commit()

        try:
            _reconcile_usage_counters(db)
            job.status = "succeeded"
            job.last_error = None
            db.commit()
            return
        except Exception as exc:
            last_error = exc
            db.rollback()
            failed_job = db.get(BackgroundJob, job_id)
            if failed_job is not None:
                failed_job.status = "failed"
                failed_job.last_error = str(exc)
                db.commit()
            logger.warning("usage reconciliation attempt failed: %s", exc)

    logger.exception("usage reconciliation job failed after retries")
    if last_error is not None:
        raise last_error


def run_usage_reconciliation_in_new_session(job_id: int) -> None:
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        run_usage_reconciliation(db, job_id)
    finally:
        db.close()
