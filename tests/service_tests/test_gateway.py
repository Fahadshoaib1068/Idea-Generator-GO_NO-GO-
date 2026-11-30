from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

API = "/api/v1"

# Contract endpoints still scheduled for later phases: they exist and answer 501.
PENDING = [
    (
        "post",
        "/ideas/idea_1/challenge",
        {"version": 1, "dimension": "competition", "claim": "Too crowded"},
    ),
    ("post", "/ideas/idea_1/whatif", {"version": 1, "change": "Narrow the segment"}),
]

# Implemented (Phase 2: profile, history; Phase 3: runs) and protected: no token means 401.
PROTECTED = [
    ("get", "/profile", None),
    ("put", "/profile", {"hours_per_week": 10, "weeks_available": 12, "goal": "portfolio"}),
    ("post", "/discover", {"niche": "devtools"}),
    ("post", "/validate", {"title": "Idea", "text": "An idea"}),
    ("get", "/runs/run_1", None),
    ("get", "/runs/run_1/events", None),
    ("post", "/runs/run_1/answer", {"question_id": "q1", "answer": "yes"}),
    ("post", "/runs/run_1/approve", {"approval_id": "a1", "decision": "approve"}),
    ("get", "/ideas", None),
    ("get", "/ideas/idea_1/versions", None),
    ("get", "/compare?a=idea_1&b=idea_2", None),
]


@pytest.mark.parametrize(("method", "path", "body"), PENDING)
def test_pending_contract_endpoints_report_not_implemented(
    api: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    response = api.request(method, API + path, json=body)
    assert response.status_code == 501, response.text
    error = response.json()["error"]
    assert error["code"] == "not_implemented"
    assert error["request_id"]


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_protected_endpoints_require_a_token(
    api: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    response = api.request(method, API + path, json=body)
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_all_contract_paths_in_openapi(api: TestClient) -> None:
    paths = api.get("/openapi.json").json()["paths"]
    expected = {
        "/auth/register",
        "/auth/login",
        "/profile",
        "/discover",
        "/validate",
        "/runs/{run_id}",
        "/runs/{run_id}/events",
        "/runs/{run_id}/answer",
        "/runs/{run_id}/approve",
        "/ideas/{idea_id}/challenge",
        "/ideas/{idea_id}/whatif",
        "/ideas",
        "/ideas/{idea_id}/versions",
        "/compare",
    }
    assert {API + p for p in expected} <= set(paths)
    assert "/metrics" in paths


def test_validation_error_uses_shared_format(api: TestClient) -> None:
    response = api.post(f"{API}/auth/register", json={"email": "nope", "password": "short"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert isinstance(error["details"], list)


def test_bad_path_id_rejected(api: TestClient) -> None:
    token = api.post(
        f"{API}/auth/register", json={"email": "a@example.com", "password": "long enough pw"}
    ).json()["access_token"]
    response = api.get(f"{API}/runs/not-a-run", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 422


def test_unknown_route_uses_shared_format(api: TestClient) -> None:
    response = api.get(f"{API}/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
