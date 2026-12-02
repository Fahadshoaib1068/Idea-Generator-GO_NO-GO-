r"""Run the M13 evaluation harness against the local system started by dev.py.

The harness builds the orchestrator in-process; this script gives it the same
settings as the local gateway (real M6 to M13 on their ports, keys from .env)
and its own SQLite file, so evaluation runs never mix with the UI's data.

    .venv\Scripts\python scripts\eval_local.py --labelled eval/verdict/labelled.jsonl --labels human
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import dev  # noqa: E402  (scripts/dev.py)

gateway = next(s for s in dev.SERVICES() if s["name"] == "gateway")
os.environ.update({k: str(v) for k, v in dict(gateway["env"]).items()})  # type: ignore[call-overload]
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./eval-local.db"

from services.agentops.evaluate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
