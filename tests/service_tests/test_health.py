"""Every service exposes /health and /ready (Guide Section 3)."""

from __future__ import annotations

import importlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.common.health import HealthService

SERVICES = [
    "gateway",
    "orchestrator",
    "scouts",
    "tools",
    "kb",
    "analyst",
    "ideation",
    "validators",
    "scorer",
    "verdict",
    "critic",
    "agentops",
]


def load_app(name: str) -> FastAPI:
    app: FastAPI = importlib.import_module(f"services.{name}.main").app
    return app


@pytest.mark.parametrize("name", SERVICES)
def test_health_and_ready(name: str) -> None:
    client = TestClient(load_app(name))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["service"] == name
    ready = client.get("/ready")
    if name == "kb":
        # M6 loads its models and stores in its lifespan, which a bare client does not
        # run: it must report not-ready rather than crash. tests/kb_tests covers ready.
        assert ready.status_code == 503
        return
    assert ready.status_code == 200
    assert ready.json()["status"] == "ok"


@pytest.mark.parametrize("name", SERVICES)
def test_metrics_and_request_id(name: str) -> None:
    client = TestClient(load_app(name))
    response = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "http_requests_total" in metrics.text


def test_failing_readiness_check_returns_503() -> None:
    app = load_app("verdict")
    health: HealthService = app.state.health

    async def database_down() -> bool:
        return False

    async def check_raises() -> bool:
        raise ConnectionError("no route")

    health.add_check("postgres", database_down)
    health.add_check("redis", check_raises)
    try:
        response = TestClient(app).get("/ready")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "unavailable"
        assert body["checks"] == {"postgres": "unavailable", "redis": "unavailable"}
        # Liveness is unaffected: the process is alive.
        assert TestClient(app).get("/health").status_code == 200
    finally:
        health._checks.clear()
