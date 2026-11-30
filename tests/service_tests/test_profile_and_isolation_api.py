"""Profiles, ideas, runs and comparison through the HTTP API, including user isolation."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from schemas import Verdict
from services.storage.cache import VerdictCache, VerdictVersionKey
from services.storage.repositories import IdeaRepository, RunRepository, VerdictRepository

API = "/api/v1"
PROFILE = {
    "skills": ["Python", "React"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "compute": "laptop",
    "goal": "portfolio",
    "interests": ["education"],
}


def login_new(api: TestClient, email: str) -> tuple[str, dict[str, str]]:
    body = api.post(
        f"{API}/auth/register", json={"email": email, "password": "long enough pw"}
    ).json()
    return body["user_id"], {"Authorization": f"Bearer {body['access_token']}"}


def seed(api: TestClient, coroutine_factory: Any) -> Any:
    """Run storage code on the app's own event loop and database."""

    async def run() -> Any:
        async with api.app.state.session_factory() as session:
            result = await coroutine_factory(session)
            await session.commit()
            return result

    return api.portal.call(run)


class TestProfile:
    def test_put_then_get(self, api: TestClient) -> None:
        user_id, headers = login_new(api, "a@example.com")
        assert api.get(f"{API}/profile", headers=headers).status_code == 404

        saved = api.put(f"{API}/profile", json=PROFILE, headers=headers)
        assert saved.status_code == 200, saved.text
        assert saved.json()["user_id"] == user_id
        assert saved.json()["skills"] == ["python", "react"]

        fetched = api.get(f"{API}/profile", headers=headers)
        assert fetched.json() == saved.json()

    def test_update_replaces_values(self, api: TestClient) -> None:
        _, headers = login_new(api, "a@example.com")
        api.put(f"{API}/profile", json=PROFILE, headers=headers)
        updated = api.put(
            f"{API}/profile",
            json={**PROFILE, "hours_per_week": 25, "goal": "startup"},
            headers=headers,
        )
        assert (updated.json()["hours_per_week"], updated.json()["goal"]) == (25, "startup")
        assert api.get(f"{API}/profile", headers=headers).json()["goal"] == "startup"

    @pytest.mark.parametrize(
        "change",
        [
            {"hours_per_week": 0},
            {"weeks_available": 60},
            {"compute": "quantum"},
            {"goal": None},
            {"user_id": "u_someoneelse"},  # the id always comes from the token
        ],
    )
    def test_invalid_profile_is_422(self, api: TestClient, change: dict[str, object]) -> None:
        _, headers = login_new(api, "a@example.com")
        response = api.put(f"{API}/profile", json={**PROFILE, **change}, headers=headers)
        assert response.status_code == 422

    def test_users_only_see_their_own_profile(self, api: TestClient) -> None:
        a_id, a = login_new(api, "a@example.com")
        b_id, b = login_new(api, "b@example.com")
        api.put(f"{API}/profile", json=PROFILE, headers=a)
        assert api.get(f"{API}/profile", headers=b).status_code == 404
        api.put(f"{API}/profile", json={**PROFILE, "hours_per_week": 40}, headers=b)
        assert api.get(f"{API}/profile", headers=a).json()["hours_per_week"] == 10
        assert api.get(f"{API}/profile", headers=a).json()["user_id"] == a_id
        assert api.get(f"{API}/profile", headers=b).json()["user_id"] == b_id

    def test_profile_change_invalidates_cached_verdicts(
        self, api: TestClient, verdict_data: dict[str, Any]
    ) -> None:
        user_id, headers = login_new(api, "a@example.com")
        api.put(f"{API}/profile", json=PROFILE, headers=headers)
        cache: VerdictCache = api.app.state.verdict_cache
        versions = VerdictVersionKey(1, "r5", "w2", "m11@v1")
        verdict = Verdict.model_validate(verdict_data)
        api.portal.call(cache.set, user_id, "idea_5", 2, versions, verdict)
        assert api.portal.call(cache.get, user_id, "idea_5", 2, versions).hit

        # Same values: version unchanged, cache kept.
        api.put(f"{API}/profile", json=PROFILE, headers=headers)
        assert api.portal.call(cache.get, user_id, "idea_5", 2, versions).hit

        api.put(f"{API}/profile", json={**PROFILE, "hours_per_week": 30}, headers=headers)
        assert not api.portal.call(cache.get, user_id, "idea_5", 2, versions).hit

        metrics = api.get("/metrics").text
        assert (
            'cache_lookups_total{service="gateway",namespace="verdict",result="hit"} 2' in metrics
        )
        assert 'namespace="verdict",result="miss"} 1' in metrics


class TestIdeasRunsAndIsolation:
    def _seed_idea_with_verdict(
        self, api: TestClient, user_id: str, title: str, verdict_data: dict[str, Any]
    ) -> tuple[str, str]:
        async def create(session: Any) -> tuple[str, str]:
            ideas = IdeaRepository(session)
            idea = await ideas.create(user_id, title, "First text")
            await ideas.add_version(idea.id, "Second text")
            version = (await ideas.list_versions(idea.id))[-1]
            run = await RunRepository(session).create(user_id, "validate", idea_id=idea.id)
            verdict = Verdict.model_validate(
                {**verdict_data, "idea_id": idea.id, "run_id": run.id, "version": 2}
            )
            await VerdictRepository(session).save(version.id, verdict)
            return idea.id, run.id

        result: tuple[str, str] = seed(api, create)
        return result

    def test_history_versions_runs_and_compare(
        self, api: TestClient, verdict_data: dict[str, Any]
    ) -> None:
        user_id, headers = login_new(api, "a@example.com")
        idea_a, run_a = self._seed_idea_with_verdict(api, user_id, "Planner", verdict_data)
        idea_b, _ = self._seed_idea_with_verdict(api, user_id, "Tutor", verdict_data)

        ideas = api.get(f"{API}/ideas", headers=headers).json()
        assert {i["idea_id"] for i in ideas} == {idea_a, idea_b}
        assert all(i["latest_version"] == 2 and i["latest_verdict"] == "GO" for i in ideas)

        versions = api.get(f"{API}/ideas/{idea_a}/versions", headers=headers).json()
        assert [v["version"] for v in versions] == [1, 2]
        assert versions[0]["verdict"] is None
        assert versions[1]["verdict"]["verdict"] == "GO"

        run = api.get(f"{API}/runs/{run_a}", headers=headers).json()
        assert (run["run_id"], run["kind"], run["state"], run["cache_hit"]) == (
            run_a,
            "validate",
            "queued",
            False,
        )

        compare = api.get(f"{API}/compare?a={idea_a}&b={idea_b}", headers=headers).json()
        assert len(compare["rows"]) == 6
        demand = next(r for r in compare["rows"] if r["dimension"] == "demand_pain")
        assert (demand["a"], demand["b"]) == (3.5, 3.5)
        risk = next(r for r in compare["rows"] if r["dimension"] == "risk")
        assert (risk["a"], risk["b"]) == (None, None)

    def test_other_users_resources_are_not_found(
        self, api: TestClient, verdict_data: dict[str, Any]
    ) -> None:
        owner_id, _ = login_new(api, "owner@example.com")
        _, intruder = login_new(api, "intruder@example.com")
        idea_id, run_id = self._seed_idea_with_verdict(api, owner_id, "Secret", verdict_data)

        assert api.get(f"{API}/ideas", headers=intruder).json() == []
        for path in (
            f"/ideas/{idea_id}/versions",
            f"/runs/{run_id}",
            f"/compare?a={idea_id}&b={idea_id}",
        ):
            response = api.get(API + path, headers=intruder)
            assert response.status_code == 404, path
            assert response.json()["error"]["code"] == "not_found"

    def test_missing_ids_are_not_found(self, api: TestClient) -> None:
        _, headers = login_new(api, "a@example.com")
        assert api.get(f"{API}/ideas/idea_nope/versions", headers=headers).status_code == 404
        assert api.get(f"{API}/runs/run_nope", headers=headers).status_code == 404
