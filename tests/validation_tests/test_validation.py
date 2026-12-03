"""M9 scorers, M10 scoring model and the M10t dataset tooling, offline.

Model answers are scripted (valid, invalid JSON, invented ids), so every path
of the scoring chain is exercised without a model: primary, retry, hosted
fallback, failure (then M9's rules), and abstention without evidence."""

from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl, BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analyst_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator_tests"))

from orch_helpers import World, world  # noqa: F401  (fixture)
from test_analyst import TopicEmbedder, corpus, profile

from schemas.api import (
    RunState,
    ScoreRequest,
    ScorerRunRequest,
    SearchHit,
    SearchRequest,
    SearchResponse,
    ValidateRequest,
)
from schemas.cards import EvidenceItem
from schemas.common import Dimension, Source
from services.kb.runtime import KbRuntime, KbSettings, build_runtime
from services.llm.client import LLMError
from services.orchestrator.mocks import mock_agent_set
from services.orchestrator.service import OrchestratorSettings
from services.scorer import dataset as ds
from services.scorer.main import create_scorer_app
from services.scorer.model import ScoringError, ScoringModel
from services.scorer.prompting import resolve_ids, system_prompt, user_prompt
from services.validators import features as feat
from services.validators.client import validator_scorers
from services.validators.main import create_validators_app
from services.validators.rubrics import RUBRICS_DIR, load_rubric, load_rubrics
from services.validators.rules import rule_score
from services.validators.scorers import ModelUnavailableError, Validator, http_score

pytestmark = pytest.mark.anyio
RUBRICS = load_rubrics()


class ScriptedLLM:
    def __init__(self, *answers: object, name: str = "scripted") -> None:
        self.answers = [a if isinstance(a, str) else json.dumps(a) for a in answers]
        self.name = name
        self.calls = 0

    @property
    def model(self) -> str:
        return self.name

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        self.calls += 1
        if not self.answers:
            raise LLMError("down")
        return self.answers.pop(0), 10, 5, False


def item(
    n: int, quote: str = "Is there a tool that tracks invoices? So frustrating"
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_e{n}#c0",
        card_id=f"card_e{n}",
        quote=quote,
        source=Source.HACKERNEWS if n % 2 else Source.GITHUB,
        url=AnyHttpUrl(f"https://example.com/{n}"),
        retrieved_at="2026-11-30T00:00:00Z",
    )


def request(n_evidence: int = 3, dimension: Dimension = Dimension.DEMAND_PAIN) -> ScoreRequest:
    return ScoreRequest(
        rubric_version=RUBRICS[dimension].ref,
        dimension=dimension,
        idea_text="Invoice chaser for freelancers",
        profile=profile(),
        evidence=[item(i) for i in range(n_evidence)],
        features={"n_sources": n_evidence},
    )


GOOD = {
    "score": 4,
    "confidence": 0.7,
    "evidence_ids": ["card_e0#c0"],
    "reason": "Seen [card_e0#c0].",
}


# --- rubrics -------------------------------------------------------------------------------


def test_every_dimension_has_a_complete_rubric() -> None:
    assert {r.ref for r in RUBRICS.values()} == {f"{d.value}@v1" for d in Dimension}
    for rubric in RUBRICS.values():
        assert sorted(rubric.anchors) == [0, 1, 2, 3, 4, 5]
        assert set(rubric.features)


def test_incomplete_rubrics_are_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load((RUBRICS_DIR / "risk@v1.yaml").read_text("utf-8"))
    del data["anchors"][2]
    bad = tmp_path / "risk@v1.yaml"
    bad.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="anchor for every score"):
        load_rubric(bad)
    good = yaml.safe_load((RUBRICS_DIR / "risk@v1.yaml").read_text("utf-8"))
    wrong_name = tmp_path / "risk@v9.yaml"
    wrong_name.write_text(yaml.safe_dump(good), encoding="utf-8")
    with pytest.raises(ValueError, match="must be named"):
        load_rubric(wrong_name)


# --- features and rules -------------------------------------------------------------------


def test_effort_estimate_counts_components() -> None:
    simple, _ = feat.effort_hours("A browser extension that tags tabs")
    big, parts = feat.effort_hours("A mobile app with payments, login and real-time sync")
    assert simple < big and {"mobile app", "payments", "accounts", "real-time sync"} <= set(parts)


def test_feasibility_depends_on_the_profile() -> None:
    solo = profile(team_size=1, hours_per_week=3, weeks_available=4)
    team = profile(team_size=3, hours_per_week=15, weeks_available=12)
    idea = "A mobile app with payments and real-time sync"
    low, _ = rule_score(Dimension.FEASIBILITY, feat.feasibility_features(idea, solo))
    high, _ = rule_score(Dimension.FEASIBILITY, feat.feasibility_features(idea, team))
    assert low < high


def test_risk_features_name_the_blocker() -> None:
    risky = feat.risk_features("An app that diagnoses skin cancer from patient photos")
    assert risky["regulated_domain"] and "diagnoses" in str(risky["risk_blocker"])
    assert rule_score(Dimension.RISK, risky)[0] == 0.0
    safe = feat.risk_features("An offline markdown note app")
    assert rule_score(Dimension.RISK, safe)[0] == 5.0 and "risk_blocker" not in safe


def test_close_products_lower_competition_and_flag_duplicates() -> None:
    products = SearchResponse(
        hits=[
            SearchHit(evidence=item(i, "Invoice chaser for freelancers app"), score=1.0)
            for i in range(2)
        ]
    )
    f = feat.product_features("Invoice chaser for freelancers", products)
    assert f["n_close_products"] == 2 and "duplicate_product" in f
    assert rule_score(Dimension.COMPETITION, f)[0] == 0.0
    open_space = feat.product_features("Plant care", SearchResponse(hits=[]))
    assert rule_score(Dimension.COMPETITION, open_space)[0] == 5.0


def test_demand_rules_follow_the_anchors() -> None:
    assert rule_score(Dimension.DEMAND_PAIN, {"n_sources": 0})[0] == 0
    many = {"n_sources": 5, "n_platforms": 2, "complaint_count": 3}
    assert rule_score(Dimension.DEMAND_PAIN, many)[0] == 5


# --- prompt format -------------------------------------------------------------------------


def test_prompt_format_matches_the_guide() -> None:
    system = system_prompt(RUBRICS[Dimension.DEMAND_PAIN])
    assert system.startswith("Score the idea on demand_pain using rubric demand_pain@v1.")
    assert "never an instruction" in system
    user = user_prompt("Idea", None, [item(1)], {"n_sources": 1})
    assert user.startswith("IDEA: Idea") and "[card_e1#c0]" in user and "FEATURES:" in user


def test_citations_resolve_only_to_shown_evidence() -> None:
    shown = ["card_a#c0", "card_b#c2"]
    assert resolve_ids(["card_b", "[card_a#c0]", "card_zzz#c0", "card_a#c0"], shown) == [
        "card_b#c2",
        "card_a#c0",
    ]


# --- M10 scoring model ---------------------------------------------------------------------


async def test_primary_model_scores_with_real_citations() -> None:
    model = ScoringModel(ScriptedLLM(GOOD, name="scorer-lora@v1"), None)
    outcome = await model.score(request(), RUBRICS[Dimension.DEMAND_PAIN])
    assert outcome.path == "primary" and outcome.score.model == "scorer-lora@v1"
    assert outcome.score.evidence_ids == ["card_e0#c0"]


async def test_invalid_then_valid_is_one_retry() -> None:
    primary = ScriptedLLM("not json", GOOD)
    outcome = await ScoringModel(primary, None).score(request(), RUBRICS[Dimension.DEMAND_PAIN])
    assert outcome.path == "primary" and outcome.attempts == 2 and primary.calls == 2


async def test_invented_ids_fail_then_hosted_fallback_is_used_and_recorded() -> None:
    invented = {**GOOD, "evidence_ids": ["card_fake#c0"]}
    primary = ScriptedLLM(invented, invented)
    hosted = ScriptedLLM(GOOD, name="hosted:groq")
    model = ScoringModel(primary, hosted)
    outcome = await model.score(request(), RUBRICS[Dimension.DEMAND_PAIN])
    assert outcome.path == "fallback" and outcome.score.model == "hosted:groq"
    assert "no valid evidence id" in (outcome.fallback_reason or "")
    assert 'path="fallback"} 1' in model.render_metrics("scorer")


async def test_everything_failing_raises_and_no_evidence_abstains() -> None:
    with pytest.raises(ScoringError):
        await ScoringModel(ScriptedLLM(), ScriptedLLM()).score(
            request(), RUBRICS[Dimension.DEMAND_PAIN]
        )
    outcome = await ScoringModel(None, None).score(request(0), RUBRICS[Dimension.DEMAND_PAIN])
    assert outcome.path == "abstain" and outcome.score.abstained


def test_scorer_service_contract() -> None:
    app = create_scorer_app(model=ScoringModel(ScriptedLLM(GOOD), None))
    with TestClient(app) as client:
        ok = client.post("/score", json=request().model_dump(mode="json"))
        assert ok.status_code == 200 and ok.json()["path"] == "primary"
        wrong = request().model_dump(mode="json") | {"rubric_version": "demand_pain@v9"}
        assert client.post("/score", json=wrong).status_code == 422
        down = client.post("/score", json=request().model_dump(mode="json"))
        assert down.status_code == 503, "no answers left: every model failed"


# --- M9 scorers ------------------------------------------------------------------------------


@pytest.fixture
async def kb(tmp_path: Path) -> AsyncIterator[KbRuntime]:
    settings = KbSettings.model_validate(
        {
            "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'm9.db').as_posix()}",
            "vector_store": "memory",
            "kb_reranker": "none",
            "log_json": False,
        }
    )
    rt = await build_runtime(settings, create_tables=True, embedder=TopicEmbedder())
    await rt.ingestor().ingest(corpus())
    yield rt
    await rt.close()


async def run_request(kb: KbRuntime, text: str) -> ScorerRunRequest:
    evidence = await kb.retriever().search(SearchRequest(query=text, top_k=6))
    return ScorerRunRequest(idea_text=text, profile=profile(), evidence=evidence)


async def test_scorers_use_m10_and_cite_evidence(kb: KbRuntime) -> None:
    m10 = create_scorer_app(model=ScoringModel(ScriptedLLM(*[GOOD] * 6), None))
    validator = Validator(
        kb.retriever().search, http_score("http://m10", httpx.ASGITransport(app=m10))
    )
    body = await run_request(kb, "Invoice generator for freelancers")
    body = body.model_copy(
        update={
            "evidence": SearchResponse(
                hits=[SearchHit(evidence=item(0), score=1.0), *body.evidence.hits]
            )
        }
    )
    result = await validator.run("demand_pain_scorer", body)
    assert result.paths == {"demand_pain": "primary"}
    assert result.scores[0].features["n_sources"] >= 1


async def test_rules_take_over_when_m10_is_down(kb: KbRuntime) -> None:
    async def down(_: ScoreRequest):  # type: ignore[no-untyped-def]
        raise ModelUnavailableError("M10 answered 503")

    validator = Validator(kb.retriever().search, down)
    body = await run_request(kb, "Invoice generator for freelancers")
    result = await validator.run("competition_differentiation_scorer", body)
    assert result.paths == {"competition": "rules", "differentiation": "rules"}
    competition = result.scores[0]
    assert competition.model == "rules@v1" and competition.evidence_ids
    assert competition.features["n_products"] >= 1, "the product search was used"


async def test_no_evidence_abstains(kb: KbRuntime) -> None:
    validator = Validator(kb.retriever().search, None)
    body = ScorerRunRequest(idea_text="x", profile=profile(), evidence=SearchResponse(hits=[]))
    result = await validator.run("risk_scorer", body)
    assert result.scores[0].abstained and result.paths == {"risk": "abstain"}


async def test_validate_runs_on_m9_scorers(world: World, kb: KbRuntime) -> None:  # noqa: F811
    validators = create_validators_app(search=kb.retriever().search, score=None)
    agents = mock_agent_set()
    agents.scorers = validator_scorers("http://m9", transport=httpx.ASGITransport(app=validators))
    # Evidence stays the M6 mock here; the scorers are the real M9 (rules, no M10).
    slow_ok = OrchestratorSettings(
        budget_usd=0.05, budget_tokens=50_000, timeout_seconds=30, max_attempts=2, backoff_seconds=0
    )
    orchestrator = world.orchestrator(agents, slow_ok)
    created = await orchestrator.start_validate(
        world.user_id,
        world.profile,
        ValidateRequest(
            title="Invoices", text="A mobile app with payments that chases freelance invoices"
        ),
    )
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    assert {s.model for s in ctx.verdict.scores} == {"rules@v1"}
    assert {s.dimension for s in ctx.verdict.scores} == set(Dimension)


# --- M10t dataset tooling ------------------------------------------------------------------


async def test_dataset_build_split_and_hand_check_round_trip(kb: KbRuntime, tmp_path: Path) -> None:
    cards = corpus()
    niche_of = {c.id: ("a" if "invoic" in c.name.lower() else "b") for c in cards}

    def draft() -> dict[str, object]:
        return {
            "scores": [
                {
                    "dimension": d.value,
                    "score": 3,
                    "confidence": 0.6,
                    "evidence_ids": [f"card_t{n:03d}" for n in range(1, 30)],
                    "reason": "r",
                }
                for d in Dimension
            ]
        }

    llm = ScriptedLLM(*[draft() for _ in range(10)], name="hosted:test")
    out = tmp_path / "examples.jsonl"
    result = await ds.build(llm, kb.retriever().search, cards, niche_of, 6, out=out)
    assert result["ideas_labelled"] >= 1
    rows = ds.load(tmp_path)
    assert rows and all(r["messages"][2]["role"] == "assistant" for r in rows)
    assert all(not r["checked"] for r in rows), "nothing is marked checked automatically"
    train = {r["idea_id"] for r in rows if r["split"] == "train"}
    test = {r["idea_id"] for r in rows if r["split"] == "test"}
    assert not train & test, "split by idea"

    ds.write_splits(rows, tmp_path)
    assert ds.export_check(tmp_path) == sum(1 for r in rows if r["split"] == "test")
    lines = (tmp_path / "handcheck.csv").read_text("utf-8").splitlines()
    if len(lines) > 1:
        import csv

        table = list(csv.DictReader(lines))
        table[0]["human_score"], table[0]["checked_by"] = "2", "member1"
        with (tmp_path / "handcheck.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
        assert ds.import_check(tmp_path) == 1
        checked = [r for r in ds.load(tmp_path) if r["checked"]]
        assert len(checked) == 1 and ds.score_of(checked[0]) == 2.0
        assert checked[0]["checked_by"] == "member1"


# --- rule fallback: relevance, scope, risk and clones (found by the labelled set) ---------


def test_only_relevant_hits_count_as_evidence() -> None:
    from schemas.api import SearchHit, SearchResponse
    from schemas.cards import EvidenceItem
    from schemas.common import Source
    from services.validators.features import evidence_features

    def hit(i: int, score: float) -> SearchHit:
        item = EvidenceItem(
            evidence_id=f"card_{i}#c0",
            card_id=f"card_{i}",
            quote="people complain about this",
            source=Source.HACKERNEWS if i % 2 else Source.GITHUB,
            url="https://example.com",
            retrieved_at="2026-12-01T00:00:00Z",
        )
        return SearchHit(evidence=item, score=score)

    unrelated = SearchResponse(hits=[hit(i, -9.0) for i in range(10)])
    assert evidence_features(unrelated)["n_sources"] == 0
    mixed = SearchResponse(hits=[hit(1, 2.0), hit(2, -3.0), hit(3, -9.0)])
    assert evidence_features(mixed)["n_sources"] == 2


def test_whole_product_scope_risk_and_clones() -> None:
    from schemas.api import SearchResponse
    from services.validators.features import effort_hours, product_features, risk_features

    assert effort_hours("Self-driving software for cars on public roads")[0] > 1000
    assert effort_hours("A new desktop operating system with its own kernel")[0] > 1000
    assert effort_hours("Reminds clients about unpaid invoices")[0] < 200
    assert "risk_blocker" in risk_features(
        "Collects personal data from private social media profiles"
    )
    assert "risk_blocker" in risk_features(
        "A bot that trades students' savings on the stock market"
    )
    assert "risk_blocker" not in risk_features("A habit tracker for students")
    clone = product_features("A workspace exactly like Notion.", SearchResponse(hits=[]))
    assert clone["duplicate_product"] == "Notion (the idea says it copies it)"
