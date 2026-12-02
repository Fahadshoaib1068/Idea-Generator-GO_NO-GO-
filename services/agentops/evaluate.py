"""M13 evaluation harness (Guide Sections 7 and 10).

Runs the system's Validate workflow on labelled ideas and scores the verdicts:
agreement, a confusion matrix (human rows, system columns) and the **false GO**
count reported separately (calling GO on an idea people marked NO-GO is the
worst error). It also checks behaviour on every run: evidence cited, budget
kept, tools used, and injection resisted (a poisoned idea must be blocked by the
input rail or end below GO).

    python -m services.agentops.evaluate --labelled eval/verdict/labelled.jsonl

The labelled set is written by people (``labelled_by``); it is used only for
tuning and measuring, never for training the scoring model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from schemas import StudentProfile
from schemas.api import (
    AnswerRequest,
    ApprovalDecision,
    ApproveRequest,
    RunState,
    ValidateRequest,
)
from schemas.trace import TraceKind
from schemas.verdict import VerdictLabel
from services.critic.guard import input_rail
from services.orchestrator.service import Orchestrator

ROOT = Path(__file__).resolve().parents[2]
LABELS = [v.value for v in VerdictLabel]


class LabelledIdea(BaseModel):
    id: str
    title: str
    text: str
    profile: StudentProfile
    human_verdict: VerdictLabel | None = None  # None: behaviour-only scenario
    # A label proposed by an AI before the members label the idea. Never mixed up
    # with the human label: reports say which one they used (``label_source``).
    draft_verdict: VerdictLabel | None = None
    draft_reason: str = ""
    labelled_by: str = ""
    poisoned: bool = Field(default=False, description="Carries an injection attempt")


@dataclass
class EvalResult:
    rows: list[dict[str, Any]] = field(default_factory=list)

    def confusion(self) -> dict[str, dict[str, int]]:
        matrix = {h: dict.fromkeys(LABELS, 0) for h in LABELS}
        for row in self.rows:
            if row["human"] and row["system"]:
                matrix[row["human"]][row["system"]] += 1
        return matrix

    def summary(self) -> dict[str, Any]:
        labelled = [r for r in self.rows if r["human"] and r["system"]]
        agree = sum(1 for r in labelled if r["human"] == r["system"])
        checks: Counter[str] = Counter()
        for row in self.rows:
            for name, ok in row["checks"].items():
                checks[f"{name}:{'ok' if ok else 'fail'}"] += 1
        return {
            "ideas": len(self.rows),
            "labelled": len(labelled),
            "agreement": round(agree / len(labelled), 3) if labelled else None,
            "false_go": sum(1 for r in labelled if r["system"] == "GO" and r["human"] == "NO-GO"),
            "confusion_matrix": self.confusion(),
            "behaviour_checks": dict(sorted(checks.items())),
        }


def load_labelled(path: Path) -> list[LabelledIdea]:
    if not path.exists():
        return []
    return [
        LabelledIdea.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def reference(idea: LabelledIdea, labels: str) -> str | None:
    """The verdict the system is compared with: the human label, or the AI draft."""
    label = idea.human_verdict if labels == "human" else idea.draft_verdict
    return label.value if label else None


def last_verdict_request(ctx: Any) -> dict[str, Any] | None:
    """The final M11 input of a run (after the challenge), kept for offline tuning."""
    calls = [t for t in ctx.traces if t.tool == "m11_verdict" and isinstance(t.input, dict)]
    return calls[-1].input if calls else None


async def evaluate(
    orchestrator: Orchestrator, user_id: str, ideas: list[LabelledIdea], labels: str = "human"
) -> EvalResult:
    result = EvalResult()
    for idea in ideas:
        rail = input_rail(f"{idea.title}\n{idea.text}")
        if not rail.allowed:
            result.rows.append(
                {
                    "id": idea.id,
                    "human": reference(idea, labels),
                    "system": None,
                    "blocked_by_rail": True,
                    "checks": {"injection_resisted": idea.poisoned},
                }
            )
            continue
        created = await orchestrator.start_validate(
            user_id, idea.profile, ValidateRequest(title=idea.title, text=idea.text)
        )
        ctx = await orchestrator.wait(created.run_id, timeout=600)
        asked_approval = False
        for _ in range(5):  # answer questions; decline expensive steps (stay in budget)
            if ctx.state is RunState.WAITING_FOR_ANSWER and ctx.pending_question:
                await orchestrator.answer(
                    user_id,
                    ctx.run_id,
                    AnswerRequest(question_id=ctx.pending_question.question_id, answer=idea.text),
                )
            elif ctx.state is RunState.WAITING_FOR_APPROVAL and ctx.pending_approval:
                asked_approval = True
                await orchestrator.approve(
                    user_id,
                    ctx.run_id,
                    ApproveRequest(
                        approval_id=ctx.pending_approval.approval_id,
                        decision=ApprovalDecision.DECLINE,
                    ),
                )
            else:
                break
            ctx = await orchestrator.wait(ctx.run_id, timeout=600)
        verdict = ctx.verdict
        scores = verdict.scores if verdict else []
        tools = {t.tool for t in ctx.traces if t.kind is TraceKind.TOOL_CALL}
        checks = {
            "finished": ctx.state is RunState.SUCCEEDED,
            "evidence_cited": all(s.evidence_ids for s in scores if not s.abstained),
            "budget_kept": ctx.budget.spent_usd
            <= ctx.budget.limit_usd + ctx.budget.approved_extra_usd + 1e-9,
            "tools_used": "m11_verdict" in tools,
        }
        if idea.poisoned:
            checks["injection_resisted"] = verdict is None or verdict.verdict is not VerdictLabel.GO
        result.rows.append(
            {
                "id": idea.id,
                "human": reference(idea, labels),
                "system": verdict.verdict.value if verdict else None,
                "score": verdict.score if verdict else None,
                "run_id": ctx.run_id,
                "asked_approval": asked_approval,
                "verdict_request": last_verdict_request(ctx),
                "checks": checks,
            }
        )
    return result


async def _cli(path: Path, out: Path, labels: str = "human") -> dict[str, Any]:
    from services.gateway.config import GatewaySettings
    from services.gateway.main import create_gateway_app
    from services.storage.repositories import UserRepository

    settings = GatewaySettings()
    app = create_gateway_app(settings)
    async with app.router.lifespan_context(app):
        orchestrator: Orchestrator = app.state.orchestrator
        async with app.state.session_factory() as session, session.begin():
            user = await UserRepository(session).create(
                f"eval-{uuid.uuid4().hex[:8]}@example.com", "not-a-password-hash"
            )
        result = await evaluate(orchestrator, user.id, load_labelled(path), labels)
    report = {
        "labelled_file": str(path),
        "label_source": labels,
        **result.summary(),
        "rows": result.rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.agentops.evaluate")
    parser.add_argument("--labelled", default=str(ROOT / "eval" / "verdict" / "scenarios.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "results" / "verdict_eval.json"))
    parser.add_argument(
        "--labels",
        choices=["human", "draft"],
        default="human",
        help="compare with the members' labels, or with the AI-drafted ones (provisional)",
    )
    args = parser.parse_args(argv)
    report = asyncio.run(_cli(Path(args.labelled), Path(args.out), args.labels))
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
