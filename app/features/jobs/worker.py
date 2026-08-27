from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.features.jobs.service import enqueue_reconciliation_job, run_usage_reconciliation_in_new_session

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.post("/reconcile-usage", status_code=202)
def reconcile_usage(background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, int | str]:
    job = enqueue_reconciliation_job(db)
    background_tasks.add_task(run_usage_reconciliation_in_new_session, job.id)
    return {"job_id": job.id, "status": "queued"}
