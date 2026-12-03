#!/usr/bin/env sh
# Smoke test of freshly built images: start the stack with docker compose,
# wait for the gateway, then register, save a profile and run Validate end to
# end. Fails (non-zero) if any step fails; the stack is always taken down.
#   TAG=<tag> REGISTRY=<registry> ./scripts/smoke_test.sh
set -eu
export TAG="${TAG:?set TAG}" REGISTRY="${REGISTRY:-localhost:5000}"
COMPOSE="docker compose -f docker-compose.app.yml -p iv-smoke"
API=http://localhost:18001/api/v1
trap '$COMPOSE down -v >/dev/null 2>&1 || true' EXIT
$COMPOSE up -d
for i in $(seq 1 60); do
  curl -fs http://localhost:18001/ready >/dev/null && break
  sleep 3
done
curl -fs http://localhost:18001/ready
EMAIL="smoke-$(date +%s)@example.com"
TOKEN=$(curl -fs -X POST "$API/auth/register" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"smoke-test-password\"}" | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
curl -fs -X PUT "$API/profile" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"skills":["python"],"hours_per_week":10,"weeks_available":12,"team_size":2,"goal":"portfolio"}' >/dev/null
RUN=$(curl -fs -X POST "$API/validate" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"title":"Smoke idea","text":"A web app that reminds freelancers about unpaid invoices every week"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["run_id"])')
for i in $(seq 1 60); do
  STATE=$(curl -fs "$API/runs/$RUN" -H "$AUTH" | python3 -c 'import json,sys;print(json.load(sys.stdin)["state"])')
  case "$STATE" in succeeded) echo "smoke test passed ($RUN)"; exit 0;; failed) echo "run failed"; exit 1;; esac
  sleep 3
done
echo "run did not finish"; exit 1
