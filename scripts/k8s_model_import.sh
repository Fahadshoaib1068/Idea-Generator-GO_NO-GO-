#!/usr/bin/env sh
# Model import (Guide Section 9.1): copy the fine-tuned GGUF (a release asset, never
# in git) into the `models` volume that the scorer-model pod reads.
#   ./scripts/k8s_model_import.sh D:/Idea_Generator/scorer-lora-v1.Q4_K_M.gguf
set -eu
export MSYS_NO_PATHCONV=1  # Git Bash on Windows: keep /models as a pod path
GGUF="${1:?usage: k8s_model_import.sh <path-to-gguf>}"
NS=idea-validator
kubectl -n "$NS" scale deploy/scorer-model --replicas=0
kubectl -n "$NS" delete pod model-import --ignore-not-found
kubectl -n "$NS" run model-import --image=busybox:1.37 --restart=Never --labels=app=model-import \
  --overrides='{"spec":{"containers":[{"name":"model-import","image":"busybox:1.37","command":["sleep","3600"],"volumeMounts":[{"name":"models","mountPath":"/models"}]}],"volumes":[{"name":"models","persistentVolumeClaim":{"claimName":"models"}}]}}'
kubectl -n "$NS" wait --for=condition=Ready pod/model-import --timeout=180s
# kubectl cp reads "D:/..." as a pod name on Windows, so copy from the file's folder.
(cd "$(dirname "$GGUF")" && kubectl -n "$NS" cp "$(basename "$GGUF")" model-import:/models/scorer-lora-v1.Q4_K_M.gguf)
kubectl -n "$NS" exec model-import -- ls -la /models
kubectl -n "$NS" delete pod model-import
kubectl -n "$NS" scale deploy/scorer-model --replicas=1
