"""Replay a stored run (Guide Section 7, Tracing).

Every M11 call in a run is traced with its full input (the scores, features and
profile, i.e. the recorded tool results) and its full output. Replaying feeds
the recorded inputs to the engine again and checks the verdicts match, so a
past decision can be reproduced and audited without calling any model::

    python -m services.agentops.replay run_abc123 [--traces traces]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Any

from schemas.api import EngineWhatIfRequest, VerdictRequest
from services.agentops.store import TraceStore
from services.verdict.engine import VerdictEngine

FIELDS = ("verdict", "score", "confidence", "stability")


@dataclass
class StepReplay:
    step_id: int
    tool: str
    recorded: dict[str, Any]
    replayed: dict[str, Any]

    @property
    def matches(self) -> bool:
        return self.recorded == self.replayed


def replay(store: TraceStore, run_id: str, engine: VerdictEngine | None = None) -> list[StepReplay]:
    engine = engine or VerdictEngine()
    steps = []
    for record in store.read(run_id):
        if record.tool not in ("m11_verdict", "m11_whatif") or record.error:
            continue
        if not isinstance(record.input, dict) or not isinstance(record.output, dict):
            continue
        rubrics = str(record.output.get("versions", {}).get("rubrics", "r1"))
        if record.tool == "m11_verdict":
            result = engine.verdict(VerdictRequest.model_validate(record.input), rubrics)
        else:
            result = engine.whatif(EngineWhatIfRequest.model_validate(record.input), rubrics)
        replayed = result.model_dump(mode="json")
        steps.append(
            StepReplay(
                record.step_id,
                record.tool,
                {k: record.output.get(k) for k in FIELDS},
                {k: replayed.get(k) for k in FIELDS},
            )
        )
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.agentops.replay")
    parser.add_argument("run_id")
    parser.add_argument("--traces", default="traces")
    args = parser.parse_args(argv)
    steps = replay(TraceStore(args.traces), args.run_id)
    print(json.dumps([{**s.__dict__, "matches": s.matches} for s in steps], indent=2))
    if not steps:
        print("no recorded M11 steps in this run")
        return 1
    return 0 if all(s.matches for s in steps) else 2


if __name__ == "__main__":
    raise SystemExit(main())
