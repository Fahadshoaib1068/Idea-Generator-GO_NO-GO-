"""Run the whole system on one machine, without Docker or Kubernetes.

    python scripts/dev.py setup     # once: knowledge base + niche analysis + UI packages
    python scripts/dev.py start     # every module + the web UI, waits until healthy
    python scripts/dev.py status
    python scripts/dev.py stop

Each module runs as its own process on its own port (as each is its own
container in Kubernetes) and they talk over HTTP. The web UI is the Vite dev
server on http://localhost:5173 and calls only the gateway.

Keys (GROQ_API_KEY, PRODUCTHUNT_TOKEN, ...) are read from .env and passed only
to the processes that need them. Logs go to .run/logs/<module>.log.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / ".run"
LOGS = RUN / "logs"
PIDS = RUN / "pids.json"
PYTHON = sys.executable
KB_DB = "sqlite+aiosqlite:///./data/kb-full.db"
APP_DB = "sqlite+aiosqlite:///./local-dev.db"
UI_DIR = ROOT / "services" / "ui"


def dotenv() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def SERVICES() -> list[dict[str, object]]:
    keys = dotenv()
    groq = keys.get("GROQ_API_KEY", "")
    secrets = {
        k: keys[k]
        for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "PRODUCTHUNT_TOKEN", "GITHUB_TOKEN")
        if keys.get(k)
    }
    kb = {"DATABASE_URL": KB_DB, "CHROMA_PATH": "data/chroma", "DB_AUTO_CREATE": "true"}
    llm = {
        "LLM_ENABLED": "true" if groq else "false",
        "LLM_PROVIDER": "groq",
        "LLM_TOOLS_MODE": "inprocess",
        **secrets,
    }
    url = "http://localhost:{}".format
    return [
        {"name": "kb", "port": 8006, "module": "services.kb.main:app", "env": {**kb}},
        {
            "name": "analyst",
            "port": 8007,
            "module": "services.analyst.main:app",
            "env": {"DATABASE_URL": KB_DB, "KB_URL": url(8006)},
        },
        {
            "name": "ideation",
            "port": 8008,
            "module": "services.ideation.main:app",
            "env": {"KB_URL": url(8006), **llm},
        },
        {
            "name": "scorer",
            "port": 8010,
            "module": "services.scorer.main:app",
            "env": {"SCORER_FALLBACK_ENABLED": "true" if groq else "false", **llm},
        },
        {
            "name": "validators",
            "port": 8009,
            "module": "services.validators.main:app",
            "env": {"KB_URL": url(8006), "SCORER_URL": url(8010)},
        },
        {"name": "verdict", "port": 8011, "module": "services.verdict.main:app", "env": {}},
        {
            "name": "critic",
            "port": 8012,
            "module": "services.critic.main:app",
            "env": {"KB_URL": url(8006)},
        },
        {
            "name": "agentops",
            "port": 8013,
            "module": "services.agentops.main:app",
            "env": {"TRACES_DIR": "traces"},
        },
        {
            "name": "gateway",
            "port": 8001,
            "module": "services.gateway.main:app",
            "env": {
                "DATABASE_URL": APP_DB,
                "DB_AUTO_CREATE": "true",
                "GATEWAY_CORS_ORIGINS": "http://localhost:5173",
                "GATEWAY_RATE_LIMIT_PER_MINUTE": "120",
                "KB_ENABLED": "true",
                "KB_URL": url(8006),
                "ANALYST_ENABLED": "true",
                "ANALYST_URL": url(8007),
                "IDEATION_ENABLED": "true",
                "IDEATION_URL": url(8008),
                "VALIDATORS_ENABLED": "true",
                "VALIDATORS_URL": url(8009),
                "VERDICT_ENABLED": "true",
                "VERDICT_URL": url(8011),
                "CRITIC_ENABLED": "true",
                "CRITIC_URL": url(8012),
                "AGENTOPS_URL": url(8013),
                "SCOUTS_ENABLED": "true",
                # Model calls take seconds; free-tier rate limits make them slower.
                "AGENT_TIMEOUT_SECONDS": "240",
                "AGENT_MAX_ATTEMPTS": "2",
                "RUN_BUDGET_USD": "0.05",
                **secrets,
            },
        },
    ]


def health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/ready", timeout=2) as r:
            return bool(r.status == 200)
    except OSError:
        return False


def kill(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGTERM)


def start() -> int:
    if PIDS.exists():
        print("Already running (or not stopped cleanly): run `python scripts/dev.py stop` first.")
        return 1
    if not (ROOT / "data" / "kb-full.db").exists():
        print("No knowledge base yet: run `python scripts/dev.py setup` first.")
        return 1
    LOGS.mkdir(parents=True, exist_ok=True)
    common = {"LOG_JSON": "false", "LOG_LEVEL": "INFO", "HF_HUB_OFFLINE": "1"}
    pids: dict[str, int] = {}
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    for svc in SERVICES():
        env = {**os.environ, **common, **svc["env"]}  # type: ignore[dict-item]
        log = (LOGS / f"{svc['name']}.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [PYTHON, "-m", "uvicorn", str(svc["module"]), "--port", str(svc["port"])],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            start_new_session=os.name != "nt",
        )
        pids[str(svc["name"])] = proc.pid
        print(f"started {svc['name']:<10} :{svc['port']} (pid {proc.pid})")
    npm = shutil.which("npm") or "npm"
    log = (LOGS / "ui.log").open("w", encoding="utf-8")
    ui = subprocess.Popen(
        [npm, "run", "dev", "--", "--port", "5173", "--strictPort"],
        cwd=UI_DIR,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
        start_new_session=os.name != "nt",
        shell=os.name == "nt",
    )
    pids["ui"] = ui.pid
    RUN.mkdir(exist_ok=True)
    PIDS.write_text(json.dumps(pids, indent=2), encoding="utf-8")
    print("waiting for health checks (the knowledge base loads two models, ~30-60 s)...")
    deadline = time.time() + 240
    pending = {str(s["name"]): int(s["port"]) for s in SERVICES()}  # type: ignore[call-overload]
    while pending and time.time() < deadline:
        for name, port in list(pending.items()):
            if health(port):
                print(f"  ready: {name}")
                del pending[name]
        time.sleep(2)
    if pending:
        print(f"NOT ready: {', '.join(pending)} (see .run/logs/<name>.log)")
        return 1
    print("\nAll modules are up. Open http://localhost:5173")
    print("API docs: http://localhost:8001/docs   Dashboard: http://localhost:8013/dashboard")
    return 0


def stop() -> int:
    if not PIDS.exists():
        print("Nothing to stop.")
        return 0
    for name, pid in json.loads(PIDS.read_text(encoding="utf-8")).items():
        kill(int(pid))
        print(f"stopped {name} (pid {pid})")
    PIDS.unlink()
    return 0


def status() -> int:
    for svc in SERVICES():
        print(
            f"{svc['name']:<10} :{svc['port']}  {'ready' if health(int(svc['port'])) else 'down'}"
        )  # type: ignore[call-overload]
    return 0


def setup() -> int:
    env = {
        **os.environ,
        "DATABASE_URL": KB_DB,
        "CHROMA_PATH": "data/chroma",
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
    }
    if not (ROOT / "data" / "kb-full.db").exists():
        snapshot = ROOT / "data" / "snapshots" / "kb-collection.jsonl"
        if not snapshot.exists():
            snapshot = ROOT / "eval" / "retrieval" / "cards.jsonl"  # committed, 553 cards
        print(f"building the knowledge base from {snapshot.relative_to(ROOT)} ...")
        subprocess.run(
            [PYTHON, "-m", "services.kb.ingest", "--snapshot", str(snapshot)],
            cwd=ROOT,
            env=env,
            check=True,
        )
    subprocess.run(
        [PYTHON, "-m", "alembic", "-x", f"url={KB_DB}", "stamp", "head"],
        cwd=ROOT,
        env=env,
        capture_output=True,
    )
    print("niche analysis ...")
    subprocess.run([PYTHON, "-m", "services.analyst.job"], cwd=ROOT, env=env, check=True)
    print("UI packages ...")
    npm = shutil.which("npm") or "npm"
    subprocess.run(
        [npm, "install", "--no-audit", "--no-fund"], cwd=UI_DIR, check=True, shell=os.name == "nt"
    )
    print("done. Next: python scripts/dev.py start")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    actions = {"start": start, "stop": stop, "status": status, "setup": setup}
    if command not in actions:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(actions[command]())
