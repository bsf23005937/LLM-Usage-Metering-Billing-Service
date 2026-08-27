from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db.models import Base, Plan, Tenant
from app.db.session import SessionLocal, engine

DEMO_FREE_TENANT_ID = "00000000-0000-4000-8000-000000000001"
DEMO_PRO_TENANT_ID = "00000000-0000-4000-8000-000000000004"


def upsert_plan(session, *, code: str, name: str, api_limit: int, token_limit: int) -> Plan:
    plan = session.query(Plan).filter_by(code=code).one_or_none()
    if plan is None:
        plan = Plan(code=code, name=name)
        session.add(plan)
    plan.api_call_limit_month = api_limit
    plan.ai_token_limit_month = token_limit
    plan.active = True
    return plan


def upsert_tenant(session, *, tenant_id: str, name: str, plan: Plan, billing_status: str) -> None:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        tenant = Tenant(id=tenant_id, name=name)
        session.add(tenant)
    tenant.plan = plan
    tenant.billing_status = billing_status


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        free = upsert_plan(
            session,
            code="free",
            name="Free",
            api_limit=1_000,
            token_limit=100_000,
        )
        pro = upsert_plan(
            session,
            code="pro",
            name="Pro",
            api_limit=100_000,
            token_limit=10_000_000,
        )
        session.flush()
        upsert_tenant(
            session,
            tenant_id=DEMO_FREE_TENANT_ID,
            name="Demo Free Tenant",
            plan=free,
            billing_status="active",
        )
        upsert_tenant(
            session,
            tenant_id=DEMO_PRO_TENANT_ID,
            name="Demo Pro Tenant",
            plan=pro,
            billing_status="active",
        )
        session.commit()
    finally:
        session.close()


if __name__ == "__main__":
    seed()
    print("Seeded plans and demo tenants.")
