"""Discover / Validate through the public API, including SSE events, answers and
approvals. Agents are the M3 mocks; storage is in-memory SQLite."""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi.testclient import TestClient

API = "/api/v1"
PROFILE = {
    "skills": ["python"],
    "hours_per_week": 15,
    "weeks_available": 12,
    "team_size": 2,
    "goal": "portfolio",
    "interests": ["education"],
}
IDEA = {
    "title": "Lab report checker",
    "text": "A tool that checks first-year lab reports for missing sections before submission",
}


def user(api: TestClient, email: str = "a@example.com", profile: bool = True) -> dict[str, str]:
    token = api.post(
        f"{API}/auth/register", json={"email": email, "password": "long enough pw"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    if profile:
        assert api.put(f"{API}/profile", json=PROFILE, headers=headers).status_code == 200
    return headers


def wait(api: TestClient, run_id: str, headers: dict[str, str]) -> dict[str, Any]:
    for _ in range(500):
        body: dict[str, Any] = api.get(f"{API}/runs/{run_id}", headers=headers).json()
        if body["state"] not in ("queued", "running"):
            return body
        time.sleep(0.01)
    raise AssertionError("run did not stop")


def sse(
    api: TestClient, run_id: str, headers: dict[str, str], **extra: str
) -> list[dict[str, Any]]:
    response = api.get(f"{API}/runs/{run_id}/events", headers={**headers, **extra})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        data = json.loads(fields["data"])
        assert int(fields["id"]) == data["seq"] and fields["event"] == data["type"]
        events.append(data)
    return events


def test_validate_end_to_end(api: TestClient) -> None:
    headers = user(api)
    created = api.post(f"{API}/validate", json=IDEA, headers=headers)
    assert created.status_code == 202
    assert created.json()["kind"] == "validate"
    run = wait(api, created.json()["run_id"], headers)
    assert run["state"] == "succeeded", run
    verdict = run["verdict"]
    assert verdict["verdict"] in {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}
    assert len(verdict["scores"]) == 6
    assert run["cost_usd"] > 0 and run["cache_hit"] is False

    # The idea and its verdict are now in the history (Phase 2 endpoints).
    ideas = api.get(f"{API}/ideas", headers=headers).json()
    assert ideas[0]["idea_id"] == verdict["idea_id"]
    assert ideas[0]["latest_verdict"] == verdict["verdict"]

    events = sse(api, run["run_id"], headers)
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert events[-1]["type"] == "result"
    assert {"agent_started", "agent_finished", "cost_update"} <= {e["type"] for e in events}
    # Last-Event-ID resumes the stream after that event.
    tail = sse(api, run["run_id"], headers, **{"Last-Event-ID": str(len(events) - 3)})
    assert [e["seq"] for e in tail] == [len(events) - 2, len(events) - 1]


def test_revalidating_unchanged_idea_is_a_visible_cache_hit(api: TestClient) -> None:
    headers = user(api)
    first = wait(
        api, api.post(f"{API}/validate", json=IDEA, headers=headers).json()["run_id"], headers
    )
    again = {**IDEA, "idea_id": first["verdict"]["idea_id"]}
    second = wait(
        api, api.post(f"{API}/validate", json=again, headers=headers).json()["run_id"], headers
    )
    assert second["cache_hit"] is True
    assert second["verdict"]["verdict"] == first["verdict"]["verdict"]
    assert 'namespace="verdict",result="hit"} 1' in api.get("/metrics").text


def test_question_and_answer_over_http(api: TestClient) -> None:
    headers = user(api)
    run_id = api.post(
        f"{API}/validate", json={"title": "Notes", "text": "Notes for students"}, headers=headers
    ).json()["run_id"]
    run = wait(api, run_id, headers)
    assert run["state"] == "waiting_for_answer"
    question = run["pending_question"]
    assert sse(api, run_id, headers)[-1]["type"] == "question"

    wrong = api.post(
        f"{API}/runs/{run_id}/answer",
        json={"question_id": "q_other", "answer": "x"},
        headers=headers,
    )
    assert wrong.status_code == 409
    ok = api.post(
        f"{API}/runs/{run_id}/answer",
        json={"question_id": question["question_id"], "answer": "First-year students"},
        headers=headers,
    )
    assert ok.status_code == 200
    assert wait(api, run_id, headers)["state"] == "succeeded"


def test_approval_over_http(api: TestClient) -> None:
    headers = user(api)
    thin = {"title": "Obscure", "text": "An obscure tool for medieval manuscript scholars"}
    run_id = api.post(f"{API}/validate", json=thin, headers=headers).json()["run_id"]
    run = wait(api, run_id, headers)
    assert run["state"] == "waiting_for_approval"
    approval = run["pending_approval"]
    assert approval["estimated_cost_usd"] > approval["budget_remaining_usd"]
    assert (
        api.post(
            f"{API}/runs/{run_id}/answer", json={"question_id": "q", "answer": "x"}, headers=headers
        ).status_code
        == 409
    )

    ok = api.post(
        f"{API}/runs/{run_id}/approve",
        json={"approval_id": approval["approval_id"], "decision": "approve"},
        headers=headers,
    )
    assert ok.status_code == 200
    done = wait(api, run_id, headers)
    assert done["state"] == "succeeded"
    assert done["cost_usd"] > 0.05


def test_discover_over_http(api: TestClient) -> None:
    headers = user(api)
    created = api.post(
        f"{API}/discover", json={"niche": "education", "max_ideas": 2}, headers=headers
    )
    assert created.status_code == 202
    run = wait(api, created.json()["run_id"], headers)
    assert run["state"] == "succeeded", run
    assert run["ideas"] and all("Clone" not in i["title"] for i in run["ideas"])
    generated = api.get(f"{API}/ideas", headers=headers).json()
    assert {i["source"] for i in generated} == {"generated"}


def test_runs_are_private_and_need_a_profile(api: TestClient) -> None:
    owner = user(api, "owner@example.com")
    intruder = user(api, "intruder@example.com")
    no_profile = user(api, "new@example.com", profile=False)

    response = api.post(f"{API}/validate", json=IDEA, headers=no_profile)
    assert response.status_code == 409

    run_id = api.post(f"{API}/validate", json=IDEA, headers=owner).json()["run_id"]
    wait(api, run_id, owner)
    for method, path, body in (
        ("get", f"/runs/{run_id}", None),
        ("get", f"/runs/{run_id}/events", None),
        ("post", f"/runs/{run_id}/answer", {"question_id": "q", "answer": "x"}),
        ("post", f"/runs/{run_id}/approve", {"approval_id": "a", "decision": "approve"}),
    ):
        assert api.request(method, API + path, json=body, headers=intruder).status_code == 404

    other_idea = api.post(
        f"{API}/validate", json={**IDEA, "idea_id": "idea_notmine"}, headers=owner
    )
    assert other_idea.status_code == 404
