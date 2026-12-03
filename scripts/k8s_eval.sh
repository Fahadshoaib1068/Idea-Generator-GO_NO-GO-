#!/usr/bin/env sh
# Nightly evaluation on the cluster (Guide Section 7): run a fresh copy of the
# evaluation Job (behaviour scenarios through the deployed system) and print its report.
#   ./scripts/k8s_eval.sh <tag>
set -eu
TAG="${1:?usage: k8s_eval.sh <tag>}"
NS=idea-validator
kubectl -n "$NS" delete job evaluation --ignore-not-found
kubectl kustomize --load-restrictor LoadRestrictionsNone k8s \
  | sed "s#\(image: iv-registry:5000/[a-z-]*\):dev\$#\1:$TAG#; s#^  suspend: true#  suspend: false#" \
  | kubectl apply -f - -l app.kubernetes.io/component=evaluation
kubectl -n "$NS" wait --for=condition=complete job/evaluation --timeout=1800s
kubectl -n "$NS" logs job/evaluation | tail -40
