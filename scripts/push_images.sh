#!/usr/bin/env sh
# Push every module image. Registry credentials come from the CI system
# (Jenkins credential), never from the repository.
#   ./scripts/push_images.sh <tag> [registry]
set -eu
TAG="${1:?usage: push_images.sh <tag> [registry]}"
REGISTRY="${2:-${REGISTRY:-localhost:5000}}"
for m in gateway orchestrator scouts tools kb analyst ideation validators scorer verdict critic agentops ui; do
  docker push "$REGISTRY/$m:$TAG"
done
