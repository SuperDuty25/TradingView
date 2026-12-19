from __future__ import annotations

import pytest

from smcdesk.api import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path, auto_market=False)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def authed(client):
    r = client.post("/api/auth/setup", json={"password": "PruebaSegura2026", "confirmation": "PruebaSegura2026"})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}

