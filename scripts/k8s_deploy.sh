#!/usr/bin/env sh
# Deploy (or roll out) the whole system at one image tag (a commit SHA).
#   ./scripts/k8s_deploy.sh <tag>
# Images come from the k3d registry (iv-registry:5000 inside the cluster).
set -eu
TAG="${1:?usage: k8s_deploy.sh <tag>}"
NS=idea-validator
RENDERED="$(mktemp)"
trap 'rm -f "$RENDERED"' EXIT
kubectl kustomize --load-restrictor LoadRestrictionsNone k8s \
  | sed "s#\(image: iv-registry:5000/[a-z-]*\):dev\$#\1:$TAG#" > "$RENDERED"
# A Job's pod template is immutable: the migration and evaluation Jobs are re-created.
kubectl -n "$NS" delete job migrate evaluation --ignore-not-found
kubectl apply -f "$RENDERED"
kubectl -n "$NS" wait --for=condition=complete job/migrate --timeout=600s
for d in $(kubectl -n "$NS" get deploy -o name); do
  kubectl -n "$NS" rollout status "$d" --timeout=1800s
done
echo "deployed tag $TAG"
