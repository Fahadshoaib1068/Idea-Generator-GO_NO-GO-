#!/usr/bin/env sh
# Build one image per module, tagged by commit SHA (never only "latest").
#   ./scripts/build_images.sh <tag> [registry]
# Each build is retried twice: a dropped connection to a base-image or package
# registry should not fail the delivery pipeline.
set -eu
TAG="${1:?usage: build_images.sh <tag> [registry]}"
REGISTRY="${2:-${REGISTRY:-localhost:5000}}"
MODULES="gateway orchestrator scouts tools kb analyst ideation validators scorer verdict critic agentops"
build() {
  for attempt in 1 2 3; do
    if docker build "$@"; then return 0; fi
    echo "build failed (attempt $attempt of 3), retrying in 20 s" >&2
    sleep 20
  done
  return 1
}
for m in $MODULES; do
  build -f "services/$m/Dockerfile" -t "$REGISTRY/$m:$TAG" .
done
build -t "$REGISTRY/ui:$TAG" services/ui
echo "built $(echo $MODULES ui | wc -w) images tagged $TAG"
