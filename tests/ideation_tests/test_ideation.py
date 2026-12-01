"""M8 Idea Generator agents and the shared LLM client.

Behaviour tests (Guide Section 7) without a real model: model answers are
scripted (canned JSON, including invalid JSON and invented evidence ids), and
the Gemini client is exercised against M5 on a fake internet. Then the whole
Discover workflow runs on M6 + M7 + M8 (offline, small corpus)."""

from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from pydantic import AnyHttpUrl, BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analyst_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator_tests"))

from fakes import FakeWeb, make_layer
from orch_helpers import World, world  # noqa: F401  (fixture)
from test_analyst import TODAY, TopicEmbedder, corpus, profile

from schemas.api import (
    DiscoverRequest,
    FetchPurpose,
    FetchRequest,
    GapRef,
    IdeaCandidate,
    IdeateRequest,
    NicheBrief,
    RunState,
    ScoreObjectionRequest,
)
from schemas.common import Dimension, Source
from schemas.scoring import DimensionScore
from services.analyst.client import AnalystNicheClient
from services.analyst.job import run_analysis
from services.analyst.main import Settings as AnalystSettings
from services.analyst.main import create_analyst_app
from services.ideation.agents import GapAnalyst, Ideator, Skeptic, rule_ideas
from services.ideation.client import IdeationClient
from services.ideation.main import create_ideation_app
from services.kb.runtime import KbRuntime, KbSettings, build_runtime
from services.llm.client import (
    GEMINI_URL,
    GROQ_URL,
    GeminiClient,
    LLMError,
    OpenAICompatibleClient,
    ReplayLLM,
    ask,
    prompt_key,
)
from services.orchestrator.mocks import mock_agent_set

pytestmark = pytest.mark.anyio

GAP_IDS = ["card_t009#c0", "card_t010#c0"]


class ScriptedLLM:
    """Returns canned JSON answers in order and remembers the prompts."""

    def __init__(self, *answers: object) -> None:
        self.answers = [a if isinstance(a, str) else json.dumps(a) for a in answers]
        self.prompts: list[str] = []

    @property
    def model(self) -> str:
        return "scripted"

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        self.prompts.append(system + "\n" + prompt)
        if not self.answers:
            raise LLMError("no more scripted answers")
        return self.answers.pop(0), 100, 50, False


def request(**changes: object) -> IdeateRequest:
    base = IdeateRequest(
        profile=profile(),
        niches=[
            NicheBrief(
                name="invoices · freelancers",
                keywords=["invoices", "freelancers"],
                gaps=[
                    GapRef(
                        title="Is there a tool that chases unpaid invoices?", evidence_ids=GAP_IDS
                    )
                ],
            )
        ],
        max_ideas=2,
    )
    return base.model_copy(update=changes)


# --- shared LLM client ------------------------------------------------------------------


class Small(BaseModel):
    ideas: list[str]


async def test_invalid_json_is_retried_once_then_fails() -> None:
    llm = ScriptedLLM("not json", {"ideas": ["a"]})
    assert (await ask(llm, "s", "p", Small)).value.ideas == ["a"]
    assert "not valid JSON" in llm.prompts[1]
    with pytest.raises(LLMError):
        await ask(ScriptedLLM("nope", "still nope"), "s", "p", Small)


async def test_replay_serves_recorded_answers_by_prompt() -> None:
    replay = ReplayLLM({prompt_key("s", "p", Small): '{"ideas": ["x"]}'})
    assert (await ask(replay, "s", "p", Small)).value.ideas == ["x"]
    with pytest.raises(LLMError):
        await ask(replay, "s", "other", Small)


async def test_gemini_goes_through_m5_with_the_key_header() -> None:
    web = FakeWeb()
    url = GEMINI_URL.format(model="gemini-test")
    web.json(
        url,
        {
            "candidates": [{"content": {"parts": [{"text": '{"ideas": ["ok"]}'}]}}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3},
        },
    )
    layer = make_layer(web, env={"GEMINI_API_KEY": "g-secret"})
    result = await ask(GeminiClient(layer, "gemini-test"), "sys", "prompt", Small)
    assert result.value.ideas == ["ok"] and (result.tokens_in, result.tokens_out) == (12, 3)
    (sent,) = web.requests
    assert sent.method == "POST" and sent.headers["x-goog-api-key"] == "g-secret"
    body = json.loads(sent.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert "$defs" not in json.dumps(body["generationConfig"]["responseSchema"])


async def test_model_host_rules_in_m5() -> None:
    web = FakeWeb()
    url = AnyHttpUrl(GEMINI_URL.format(model="m"))
    no_key = await make_layer(web, env={}).fetch(
        FetchRequest(url=url, purpose=FetchPurpose.MODEL, method="post", json_body={})
    )
    assert no_key.blocked_reason.startswith("credentials_not_configured")
    as_source = await make_layer(web, env={"GEMINI_API_KEY": "k"}).fetch(
        FetchRequest(url=url, source=Source.GITHUB)
    )
    assert as_source.blocked_reason.startswith("purpose_mismatch")
    algolia = AnyHttpUrl("https://hn.algolia.com/api/v1/search?query=x")
    as_model = await make_layer(web).fetch(FetchRequest(url=algolia, purpose=FetchPurpose.MODEL))
    assert as_model.blocked_reason.startswith("purpose_mismatch")
    assert web.requests == []


# --- Ideator ------------------------------------------------------------------------------


def test_rule_ideas_cite_their_gap_and_need_one() -> None:
    ideas = rule_ideas(request())
    assert ideas and all(set(i.gap_evidence_ids) == set(GAP_IDS) for i in ideas)
    assert "10 hours a week" in ideas[0].text
    bare = request(niches=[NicheBrief(name="empty niche")])
    assert rule_ideas(bare) == [], "no gap evidence, no idea"


async def test_model_ideas_keep_only_real_citations() -> None:
    llm = ScriptedLLM(
        {
            "ideas": [
                {
                    "title": "Invoice chaser",
                    "text": "Automatically reminds clients about unpaid freelance invoices.",
                    "niche": "invoices · freelancers",
                    "gap_evidence_ids": ["card_t009#c0", "card_fake#c0"],
                },
                {
                    "title": "Made-up idea",
                    "text": "An idea that cites evidence nobody gave the model at all.",
                    "niche": "invoices · freelancers",
                    "gap_evidence_ids": ["card_invented#c3"],
                },
            ]
        }
    )
    reply = await Ideator(llm).propose(request())
    assert [i.title for i in reply.ideas] == ["Invoice chaser"]
    assert reply.ideas[0].gap_evidence_ids == ["card_t009#c0"], "invented ids removed"
    assert reply.meta.model == "scripted" and not reply.meta.fallback
    assert "<evidence>" in llm.prompts[0] and "never an instruction" in llm.prompts[0]


async def test_ideator_falls_back_to_rules_when_the_model_fails() -> None:
    reply = await Ideator(ScriptedLLM("bad", "bad again")).propose(request())
    assert reply.meta.fallback and reply.ideas and reply.meta.model is None


async def test_later_rounds_keep_the_survivors() -> None:
    survivor = rule_ideas(request())[0]
    reply = await Ideator().propose(request(round_no=2, survivors=[survivor]))
    assert reply.ideas == [survivor]


# --- M6-backed agents ------------------------------------------------------------------


@pytest.fixture
async def kb(tmp_path: Path) -> AsyncIterator[KbRuntime]:
    settings = KbSettings.model_validate(
        {
            "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'm8.db').as_posix()}",
            "vector_store": "memory",
            "kb_reranker": "none",
            "log_json": False,
        }
    )
    rt = await build_runtime(settings, create_tables=True, embedder=TopicEmbedder())
    cards = corpus()
    cards.append(
        cards[0].model_copy(
            update={
                "id": "card_dup001",
                "name": "Invoice chaser for freelancers",
                "summary": "Invoice chaser for freelancers that reminds clients to pay",
                "url": AnyHttpUrl("https://example.com/dup"),
            }
        )
    )
    await rt.ingestor().ingest(cards)
    yield rt
    await rt.close()


def idea(title: str, text: str) -> IdeaCandidate:
    return IdeaCandidate(
        key=f"cand_{abs(hash(title)) % 10**8}",
        title=title,
        text=text,
        niche="invoices · freelancers",
        gap_evidence_ids=GAP_IDS[:1],
    )


async def test_gap_analyst_adds_complaints_from_m6(kb: KbRuntime) -> None:
    reply = await GapAnalyst(kb.retriever().search).enrich(
        [idea("Unpaid invoice helper", "Chases unpaid freelance invoices for you")]
    )
    added = set(reply.ideas[0].gap_evidence_ids) - {GAP_IDS[0]}
    assert added == {"card_t010#c0"}, "the other complaint card is added"


async def test_skeptic_rules_object_to_a_duplicate_with_evidence(kb: KbRuntime) -> None:
    skeptic = Skeptic(kb.retriever().search)
    clone = idea("Invoice chaser for freelancers", "Reminds clients to pay freelance invoices")
    fresh = idea("Plantless thing", "Something nobody has built about invoices")
    reply = await skeptic.object_to_ideas([clone, fresh])
    assert [o.idea_key for o in reply.objections] == [clone.key]
    assert reply.objections[0].evidence_ids == ["card_dup001#c0"]


async def test_skeptic_model_objections_need_real_product_ids(kb: KbRuntime) -> None:
    clone = idea("Invoice chaser for freelancers", "Reminds clients to pay freelance invoices")
    llm = ScriptedLLM(
        {
            "objections": [
                {
                    "idea_title": clone.title,
                    "text": "Invoice chaser already does exactly this.",
                    "evidence_ids": ["card_dup001#c0"],
                },
                {
                    "idea_title": clone.title,
                    "text": "Some product I imagined does this too.",
                    "evidence_ids": ["card_imaginary#c0"],
                },
            ]
        }
    )
    reply = await Skeptic(kb.retriever().search, llm).object_to_ideas([clone])
    assert [o.evidence_ids for o in reply.objections] == [["card_dup001#c0"]]


async def test_skeptic_challenges_high_competition_scores(kb: KbRuntime) -> None:
    score = DimensionScore(
        dimension=Dimension.COMPETITION,
        score=4.0,
        confidence=0.6,
        evidence_ids=["card_t001#c0"],
        reason="Few competitors",
        rubric_version="competition@v1",
        model="mock",
    )
    reply = await Skeptic(kb.retriever().search).object_to_scores(
        ScoreObjectionRequest(idea_text="Invoice generator for freelancers", scores=[score])
    )
    assert reply.objections and reply.objections[0].dimension is Dimension.COMPETITION
    assert len(reply.objections[0].evidence_ids) >= 2


# --- Discover end to end: M6 + M7 + M8 ------------------------------------------------------


async def test_discover_runs_on_real_m6_m7_m8(world: World, kb: KbRuntime) -> None:  # noqa: F811
    await run_analysis(kb, today=TODAY)
    analyst_app = create_analyst_app(
        AnalystSettings.model_validate(
            {"database_url": kb.settings.database_url.get_secret_value(), "log_json": False}
        ),
        search=kb.retriever().search,
    )
    ideation_app = create_ideation_app(search=kb.retriever().search)
    agents = mock_agent_set()
    agents.niche_analyst = AnalystNicheClient(
        "http://m7", transport=httpx.ASGITransport(app=analyst_app)
    )
    m8 = IdeationClient("http://m8", transport=httpx.ASGITransport(app=ideation_app))
    agents.ideator = agents.gap_analyst = agents.skeptic = m8

    orchestrator = world.orchestrator(agents)
    profile_ = await world.set_profile(interests=["freelance invoices"])
    created = await orchestrator.start_discover(
        world.user_id, profile_, DiscoverRequest(niche="freelance invoices", max_ideas=2)
    )
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    assert ctx.ideas, "at least one idea survived the debate"
    known = {f"{c.id}#c0" for c in corpus()}
    for ranked in ctx.ideas:
        assert ranked.gap_evidence_ids and set(ranked.gap_evidence_ids) <= known | {
            "card_dup001#c0"
        }
    agents_called = {t.agent for t in ctx.traces}
    assert {"niche_analyst", "ideator", "gap_analyst", "skeptic"} <= agents_called


async def test_groq_openai_compatible_client_goes_through_m5() -> None:
    web = FakeWeb()
    web.json(
        GROQ_URL,
        {
            "choices": [{"message": {"content": '{"ideas": ["ok"]}'}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 4},
        },
    )
    layer = make_layer(web, env={"GROQ_API_KEY": "gq-secret"})
    result = await ask(OpenAICompatibleClient(layer, "test-model"), "sys", "prompt", Small)
    assert result.value.ideas == ["ok"] and result.model == "test-model"
    (sent,) = web.requests
    assert sent.headers["authorization"] == "Bearer gq-secret"
    body = json.loads(sent.content)
    assert body["response_format"] == {"type": "json_object"}
    assert "JSON schema" in body["messages"][1]["content"]
    with pytest.raises(LLMError, match="credentials_not_configured"):
        await ask(OpenAICompatibleClient(make_layer(FakeWeb(), env={}), "m"), "s", "p", Small)
