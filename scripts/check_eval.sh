#!/usr/bin/env sh
# Nightly evaluation (Jenkins): run the M13 harness and fail if any behaviour
# check fails or, with a labelled set, if agreement falls below the baseline.
#   LABELLED=eval/verdict/labelled.jsonl ./scripts/check_eval.sh
set -eu
LABELLED="${LABELLED:-eval/verdict/scenarios.jsonl}"
python -m services.agentops.evaluate --labelled "$LABELLED" --out eval/results/verdict_eval.json
python - <<'PY'
import json, sys
report = json.load(open("eval/results/verdict_eval.json"))
failed = {k: v for k, v in report["behaviour_checks"].items() if k.endswith(":fail")}
if failed:
    sys.exit(f"behaviour checks failed: {failed}")
baseline = 0.0
try:
    baseline = json.load(open("eval/verdict/baseline.json"))["agreement"]
except FileNotFoundError:
    pass
if report["agreement"] is not None and report["agreement"] < baseline - 0.05:
    sys.exit(f"agreement {report['agreement']} below baseline {baseline}")
print("evaluation ok:", {k: report[k] for k in ("ideas", "labelled", "agreement", "false_go")})
PY
