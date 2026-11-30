from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from schemas import Goal
from schemas.api import ProfileUpdate
from services.common.errors import NotFoundError
from services.gateway.main import create_gateway_app
from services.gateway.repositories.profile_repository import InMemoryProfileRepository
from services.gateway.services.profile_service import ProfileService

API = "/api/v1"

# Every public endpoint from Guide Section 3, with a valid body where one is needed.
CONTRACT = [
    ("post", "/auth/register", {"email": "a@example.com", "password": "longenough"}),
    ("post", "/auth/login", {"email": "a@example.com", "password": "x"}),
    ("get", "/profile", None),
    ("put", "/profile", {"hours_per_week": 10, "weeks_available": 12, "goal": "portfolio"}),
    ("post", "/discover", {"niche": "devtools"}),
    ("post", "/validate", {"title": "Idea", "text": "An idea"}),
    ("get", "/runs/run_1", None),
    ("get", "/runs/run_1/events", None),
    ("post", "/runs/run_1/answer", {"question_id": "q1", "answer": "yes"}),
    ("post", "/runs/run_1/approve", {"approval_id": "a1", "decision": "approve"}),
    (
        "post",
        "/ideas/idea_1/challenge",
        {"version": 1, "dimension": "competition", "claim": "Too crowded"},
    ),
    ("post", "/ideas/idea_1/whatif", {"version": 1, "change": "Narrow the segment"}),
    ("get", "/ideas", None),
    ("get", "/ideas/idea_1/versions", None),
    ("get", "/compare?a=idea_1&b=idea_2", None),
]


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_gateway_app())


@pytest.mark.parametrize(("method", "path", "body"), CONTRACT)
def test_contract_endpoints_exist_and_report_not_implemented(
    client: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    response = client.request(method, API + path, json=body)
    assert response.status_code == 501, response.text
    error = response.json()["error"]
    assert error["code"] == "not_implemented"
    assert error["request_id"]


def test_all_contract_paths_in_openapi(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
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


def test_validation_error_uses_shared_format(client: TestClient) -> None:
    response = client.post(f"{API}/auth/register", json={"email": "nope", "password": "short"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert isinstance(error["details"], list)


def test_bad_path_id_rejected(client: TestClient) -> None:
    response = client.get(f"{API}/runs/not-a-run")
    assert response.status_code == 422


def test_unknown_route_uses_shared_format(client: TestClient) -> None:
    response = client.get(f"{API}/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


class TestProfileService:
    """Service + repository layers, tested without HTTP or a database."""

    def test_update_then_get(self) -> None:
        async def scenario() -> None:
            service = ProfileService(InMemoryProfileRepository())
            update = ProfileUpdate(hours_per_week=10, weeks_available=12, goal=Goal.STARTUP)
            saved = await service.update_profile("u_7", update)
            assert saved.user_id == "u_7"
            fetched = await service.get_profile("u_7")
            assert fetched == saved

        asyncio.run(scenario())

    def test_missing_profile_raises_not_found(self) -> None:
        async def scenario() -> None:
            service = ProfileService(InMemoryProfileRepository())
            with pytest.raises(NotFoundError):
                await service.get_profile("u_404")

        asyncio.run(scenario())
