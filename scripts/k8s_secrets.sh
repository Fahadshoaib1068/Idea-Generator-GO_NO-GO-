#!/usr/bin/env sh
# Create or update the Secret `app-secrets` from the developer's .env (never committed).
# Keys that are missing in .env are generated once and kept on later runs.
#   ./scripts/k8s_secrets.sh
set -eu
NS=idea-validator
PY="${PYTHON:-python3}"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
existing() { kubectl -n "$NS" get secret app-secrets -o "jsonpath={.data.$1}" 2>/dev/null | base64 -d 2>/dev/null || true; }
fromenv() { [ -f .env ] && grep -E "^$1=" .env | head -1 | cut -d= -f2- | sed 's/ #.*//; s/^"//; s/"$//' || true; }
random() { "$PY" -c 'import secrets;print(secrets.token_urlsafe(32))'; }
PG="$(existing POSTGRES_PASSWORD)"; [ -n "$PG" ] || PG="$(random)"
JWT="$(existing JWT_SECRET)"; [ -n "$JWT" ] || JWT="$(random)$(random)"
umask 077
{
  echo "POSTGRES_PASSWORD=$PG"
  echo "DATABASE_URL=postgresql+asyncpg://app:$PG@postgres:5432/idea_validator"
  echo "REDIS_URL=redis://redis:6379/0"
  echo "JWT_SECRET=$JWT"
  for k in GROQ_API_KEY PRODUCTHUNT_TOKEN; do v="$(fromenv "$k")"; [ -n "$v" ] && echo "$k=$v"; done
} > "$TMP"
kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"
kubectl -n "$NS" create secret generic app-secrets --from-env-file="$TMP" --dry-run=client -o yaml | kubectl apply -f -
echo "secret app-secrets updated (values not printed)"
