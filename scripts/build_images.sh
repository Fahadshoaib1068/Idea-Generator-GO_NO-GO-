#!/usr/bin/env sh
# Build one image per module, tagged by commit SHA (never only "latest").
#   ./scripts/build_images.sh <tag> [registry]
set -eu
TAG="${1:?usage: build_images.sh <tag> [registry]}"
REGISTRY="${2:-${REGISTRY:-localhost:5000}}"
MODULES="gateway orchestrator scouts tools kb analyst ideation validators scorer verdict critic agentops"
for m in $MODULES; do
  docker build -f "services/$m/Dockerfile" -t "$REGISTRY/$m:$TAG" .
done
docker build -t "$REGISTRY/ui:$TAG" services/ui
echo "built $(echo $MODULES ui | wc -w) images tagged $TAG"
