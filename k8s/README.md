# Kubernetes manifests (M14)

Namespace: `idea-validator`. Nothing here is applied in Phase 1.

Planned objects (Guide Section 9):

- Deployments and Services: M1, M3, M5, M6, M7, M8/M9, M10, M11, M12, M13
- StatefulSets / PVCs: Postgres, vector store, Redis (if persistent)
- CronJobs: scouts, ingestion and freshness check. Jobs: evaluation, fine-tuned model import
- ConfigMaps: weights, thresholds, floors (`config/verdict.yaml`), rubric versions, budgets. Secrets: API keys, DB password
- NetworkPolicy: default-deny egress, allow DNS and in-namespace traffic, internet egress **only** for M5 pods
- Every workload: liveness `/health`, readiness `/ready`, measured requests and limits, non-root, image pinned to a commit SHA
- HPA on the gateway. RollingUpdate with `maxUnavailable: 0`, with `kubectl rollout undo` demonstrated
