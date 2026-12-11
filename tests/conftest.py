import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import db
from app.main import app
from app.models import Base


@pytest.fixture()
def engine():
    url = os.environ.get("TEST_DATABASE_URL", "sqlite://")
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}, "poolclass": StaticPool}
    eng = create_engine(url, **kwargs)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def client(session_factory):
    def override():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[db.get_session] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def issue(client):
    def _issue(amount=10000, **extra):
        r = client.post("/vouchers", json={"amount_cents": amount, **extra})
        assert r.status_code == 201, r.text
        return r.json()

    return _issue
