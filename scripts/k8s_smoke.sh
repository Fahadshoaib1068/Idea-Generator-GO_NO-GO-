#!/usr/bin/env sh
# Smoke test of the system running on Kubernetes, through the Ingress:
# register, save a profile, run Validate end to end.
#   BASE=http://localhost:8088 ./scripts/k8s_smoke.sh
set -eu
BASE="${BASE:-http://localhost:8088}"
API="$BASE/api/v1"
PY="${PYTHON:-python3}"
# Keep Traefik's sticky cookie: a live run is held by the gateway replica that started it.
JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT
curl() { command curl -b "$JAR" -c "$JAR" "$@"; }
EMAIL="smoke-$(date +%s)@example.com"
TOKEN=$(curl -fs -X POST "$API/auth/register" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"smoke-test-password\"}" | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
curl -fs -X PUT "$API/profile" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"skills":["python"],"hours_per_week":10,"weeks_available":12,"team_size":2,"goal":"portfolio"}' >/dev/null
RUN=$(curl -fs -X POST "$API/validate" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"title":"Smoke idea","text":"A web app that reminds freelancers about unpaid invoices every week"}' \
  | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["run_id"])')
for i in $(seq 1 200); do
  STATE=$(curl -fs "$API/runs/$RUN" -H "$AUTH" | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["state"])')
  case "$STATE" in
    succeeded) echo "smoke test passed ($RUN)"; exit 0;;
    failed) echo "run failed ($RUN)"; exit 1;;
    waiting_for_approval)  # the smoke user declines deep search to stay in budget
      APR=$(curl -fs "$API/runs/$RUN" -H "$AUTH" | "$PY" -c 'import json,sys;print(json.load(sys.stdin)["pending_approval"]["approval_id"])')
      curl -fs -X POST "$API/runs/$RUN/approve" -H "$AUTH" -H 'Content-Type: application/json' \
        -d "{\"approval_id\":\"$APR\",\"decision\":\"decline\"}" >/dev/null;;
  esac
  sleep 3
done
echo "run did not finish"; exit 1
