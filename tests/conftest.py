from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

FREE_TENANT_ID = "00000000-0000-4000-8000-000000000001"
OTHER_TENANT_ID = "00000000-0000-4000-8000-000000000002"
PAST_DUE_TENANT_ID = "00000000-0000-4000-8000-000000000003"


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    from app.db.models import Base, Plan, Tenant

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    free = Plan(
        code="free",
        name="Free",
        api_call_limit_month=1_000,
        ai_token_limit_month=100_000,
    )
    pro = Plan(
        code="pro",
        name="Pro",
        api_call_limit_month=100_000,
        ai_token_limit_month=10_000_000,
    )
    session.add_all([free, pro])
    session.flush()
    session.add_all(
        [
            Tenant(id=FREE_TENANT_ID, name="Demo Free", plan_id=free.id, billing_status="active"),
            Tenant(id=OTHER_TENANT_ID, name="Other Tenant", plan_id=free.id, billing_status="active"),
            Tenant(id=PAST_DUE_TENANT_ID, name="Past Due Pro", plan_id=pro.id, billing_status="past_due"),
        ]
    )
    session.commit()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    from app.db.session import get_db
    from app.main import create_app

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
