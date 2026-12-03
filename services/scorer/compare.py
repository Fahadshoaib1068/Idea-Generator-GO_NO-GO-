"""M10t comparison (Guide Section 6.3): base vs fine-tuned vs hosted model.

Runs each model on the test examples and reports, in one table:
agreement with the labels (mean absolute error, share within 1 point),
valid-JSON rate, share of answers citing only real evidence ids, latency and
cost per score.

    python -m services.scorer.compare                                   # hosted only (Groq via M5)
    python -m services.scorer.compare --endpoint base=http://localhost:8081/v1 \\
                                      --endpoint scorer-lora@v1=http://localhost:8080/v1

Labels: the **hand-checked** test examples when there are any; otherwise all
test examples with their draft (hosted-model) labels, and the report says so.
Comparing the hosted model with its own draft labels flatters it; that caveat
is printed in the result.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from services.llm.client import LLMClient, LLMError
from services.scorer.dataset import DATA, load, score_of
from services.scorer.model import LocalModelClient
from services.scorer.prompting import ModelScore, resolve_ids

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "eval" / "results" / "finetune" / "comparison.json"


def _shown_ids(user_content: str) -> list[str]:
    ids = []
    for line in user_content.splitlines():
        if line.startswith("[card_") and "]" in line:
            ids.append(line[1 : line.index("]")])
    return ids


async def evaluate(
    llm: LLMClient,
    rows: list[dict[str, Any]],
    cost_per_call: float = 0.0,
    retries: int = 0,
    wait_seconds: float = 10.0,
) -> dict[str, Any]:
    errors: list[float] = []
    within = valid = real = unavailable = 0
    latencies: list[float] = []
    details: list[dict[str, Any]] = []  # per example, to find where a model did not help
    for row in rows:
        system, user = row["messages"][0]["content"], row["messages"][1]["content"]
        text = None
        for attempt in range(retries + 1):
            started = time.perf_counter()
            try:
                text, *_ = await llm.generate(system, user, ModelScore)
                break
            except LLMError as exc:
                if "rate" not in str(exc).lower() or attempt == retries:
                    break
                # A free-tier rate limit says nothing about the model: wait and ask again.
                await asyncio.sleep(min(60.0, wait_seconds * 2**attempt))
        latencies.append((time.perf_counter() - started) * 1000)
        if text is None:
            unavailable += 1  # still rate-limited: not counted as an invalid answer
            continue
        try:
            answer = ModelScore.model_validate_json(text)
        except ValidationError:
            continue
        valid += 1
        shown = _shown_ids(user)
        if answer.evidence_ids and len(resolve_ids(answer.evidence_ids, shown)) == len(
            set(answer.evidence_ids)
        ):
            real += 1
        error = abs(answer.score - score_of(row))
        errors.append(error)
        details.append(
            {
                "id": row["id"],
                "dimension": row["dimension"],
                "label": score_of(row),
                "predicted": answer.score,
                "error": round(error, 2),
                "reason": answer.reason[:200],
            }
        )
        within += error <= 1
    n = len(rows) - unavailable  # answers actually obtained (valid or not)
    return {
        "model": llm.model,
        "n": n,
        "unavailable": unavailable,
        "mae": round(statistics.mean(errors), 3) if errors else None,
        "within_1": round(within / n, 3) if n else None,
        "valid_json_rate": round(valid / n, 3) if n else None,
        "real_evidence_rate": round(real / n, 3) if n else None,
        "latency_ms": round(statistics.mean(latencies), 1) if latencies else None,
        "cost_per_score_usd": cost_per_call,
        "details": details,
    }


def test_rows() -> tuple[list[dict[str, Any]], str]:
    rows = [r for r in load() if r["split"] == "test"]
    checked = [r for r in rows if r["checked"]]
    if checked:
        return checked, "hand-checked test examples"
    return rows, "draft (hosted-model) labels: NOT hand-checked yet"


async def run(endpoints: dict[str, str], hosted: bool, limit: int | None = None) -> dict[str, Any]:
    rows, labels = test_rows()
    rows = rows[:limit] if limit else rows
    results = []
    for label, url in endpoints.items():
        results.append(await evaluate(LocalModelClient(url, label, timeout=300.0), rows))
    if hosted:
        from services.llm.client import OpenAICompatibleClient
        from services.tools.config import load_config
        from services.tools.fetcher import ToolLayer

        layer = ToolLayer(load_config())
        try:
            results.append(
                await evaluate(OpenAICompatibleClient(layer, temperature=0.0), rows, retries=5)
            )
        finally:
            await layer.close()
    report = {
        "labels": labels,
        "caveat": "The hosted model drafted the labels, so its agreement is flattered "
        "until the test set is hand-checked."
        if "NOT" in labels
        else "",
        "results": results,
    }
    colab = ROOT / "eval" / "results" / "finetune" / "finetune_results.json"
    if colab.exists():
        report["colab"] = json.loads(colab.read_text(encoding="utf-8"))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.scorer.compare")
    parser.add_argument("--endpoint", action="append", default=[], help="label=base_url")
    parser.add_argument("--no-hosted", action="store_true")
    parser.add_argument("--limit", type=int, help="only the first N test examples (rate limits)")
    parser.add_argument("--out", default=str(OUT), help="where to write the report")
    args = parser.parse_args(argv)
    endpoints = dict(item.split("=", 1) for item in args.endpoint)
    report = asyncio.run(run(endpoints, hosted=not args.no_hosted, limit=args.limit))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"written to {out} (examples from {DATA})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
