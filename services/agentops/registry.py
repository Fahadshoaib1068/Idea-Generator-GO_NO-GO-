"""M13 prompt and rubric registry (Guide Section 7).

Every rubric file and every agent prompt has a version and a content hash. A
changed prompt or rubric under the same version is reported as **drift**
(``changed_without_new_version``), so "a change means a new version and a new
evaluation" is checkable. Verdicts record the versions they used
(``Verdict.versions``: engine, rubrics, profile weights).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from services.ideation.agents import EVIDENCE_RULE, Ideator, Skeptic
from services.scorer.prompting import system_prompt
from services.validators.rubrics import RUBRICS_DIR, load_rubrics, rubric_set_version
from services.verdict.engine import CONFIG_PATH, ENGINE_VERSION, load_config

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "config" / "registry.lock.json"

# Prompt versions: bump the version whenever the text changes (the lock file tells).
PROMPTS = {
    "ideator": ("ideator@v1", Ideator.SYSTEM),
    "skeptic": ("skeptic@v1", Skeptic.SYSTEM),
    "evidence_rule": ("evidence_rule@v1", EVIDENCE_RULE),
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def snapshot() -> dict[str, Any]:
    rubrics = load_rubrics()
    entries: dict[str, dict[str, str]] = {}
    for dimension, rubric in rubrics.items():
        path = RUBRICS_DIR / f"{rubric.ref}.yaml"
        entries[f"rubric:{dimension.value}"] = {
            "version": rubric.ref,
            "sha": _sha(path.read_text(encoding="utf-8")),
        }
        entries[f"prompt:scorer:{dimension.value}"] = {
            "version": f"scorer-prompt:{rubric.ref}",
            "sha": _sha(system_prompt(rubric)),
        }
    for name, (version, text) in PROMPTS.items():
        entries[f"prompt:{name}"] = {"version": version, "sha": _sha(text)}
    config = load_config()
    entries["verdict_rules"] = {
        "version": config.version,
        "sha": _sha(CONFIG_PATH.read_text(encoding="utf-8")),
    }
    return {
        "engine": ENGINE_VERSION,
        "rubric_set": rubric_set_version(rubrics),
        "entries": entries,
    }


def compare_to_lock(current: dict[str, Any], lock_path: Path = LOCK) -> dict[str, Any]:
    if not lock_path.exists():
        return {"lock": None, "changed_without_new_version": [], "new": sorted(current["entries"])}
    locked = json.loads(lock_path.read_text(encoding="utf-8"))["entries"]
    changed = [
        key
        for key, entry in current["entries"].items()
        if key in locked
        and locked[key]["version"] == entry["version"]
        and locked[key]["sha"] != entry["sha"]
    ]
    new = sorted(set(current["entries"]) - set(locked))
    return {"lock": str(lock_path.name), "changed_without_new_version": changed, "new": new}


def write_lock(lock_path: Path = LOCK) -> None:
    lock_path.write_text(json.dumps(snapshot(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_lock()
    print(f"wrote {LOCK}")
