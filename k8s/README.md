# Kubernetes (M14)

The whole system runs in namespace `idea-validator` on a local **k3d** cluster (k3s in Docker).
- k3s's embedded network-policy controller enforces NetworkPolicy.
- Its metrics-server feeds `kubectl top` and the HPA.
- Its Traefik is the Ingress.

Every image is pinned to a commit SHA. All state lives on the D: drive (the laptop's C: is full).

## Run it

```powershell
# once: cluster + local registry, volumes on D:
k3d cluster create idea-validator --servers 1 --agents 0 --registry-create iv-registry:0.0.0.0:5055 `
  --port "8088:80@loadbalancer" -v "D:/Idea_Generator/k3d/storage:/var/lib/rancher/k3s/storage@server:0"
kubectl config set-cluster k3d-idea-validator --server=https://127.0.0.1:<api port from `docker port k3d-idea-validator-serverlb`>
bash scripts/k8s_secrets.sh                      # Secret app-secrets from .env (values never printed)

# build, push, deploy one commit
$TAG = git rev-parse --short=7 HEAD
bash scripts/build_images.sh $TAG localhost:5055
bash scripts/push_images.sh  $TAG localhost:5055
bash scripts/k8s_deploy.sh   $TAG                # applies k8s/, runs migrations, waits for every rollout

# once: the fine-tuned model and the knowledge base
bash scripts/k8s_model_import.sh D:/Idea_Generator/scorer-lora-v1.Q4_K_M.gguf
kubectl -n idea-validator create job ingest-seed --from=cronjob/ingest   # after copying cards.jsonl into the snapshots volume

# check
$env:BASE = "http://localhost:8088"; bash scripts/k8s_smoke.sh             # register, profile, Validate
```

The UI is at http://localhost:8088 (Ingress: `/` is the UI, `/api` is the gateway).

## Objects (Guide Section 9.1)

| Object | Used for |
|---|---|
| Deployments + Services | gateway (M1 + M3), tools (M5), kb (M6), analyst (M7), ideation (M8), validators (M9), scorer (M10), scorer-model (M10 llama.cpp server, 0 replicas by default on the laptop), verdict (M11), critic (M12), agentops (M13), ui |
| StatefulSets + PVCs | `postgres` (2 Gi), `chroma` (2 Gi). Redis is a Deployment, because its cache can be rebuilt |
| PVCs | `snapshots` (scout output, read by ingestion), `traces` (M13), `models` (the GGUF) |
| CronJobs | `scouts` (every 6 h, through M5), `ingest` (M6i, then M7 re-analysis) |
| Jobs | `migrate` (Alembic, on every deploy), `evaluation` (M13 harness, suspended until Jenkins' nightly run starts a copy) |
| ConfigMaps | `app-config` (URLs, budgets, modes), `verdict-config` (`config/verdict.yaml`: weights, thresholds, floors), `tool-layer-config` (allow-list), `scout-queries`, `eval-scenarios` |
| Secret | `app-secrets` (DB URL and password, JWT secret, Groq key, Product Hunt token), created by `scripts/k8s_secrets.sh` |
| Probes | startup, readiness `/ready` and liveness `/health` on every service; `pg_isready` and `redis-cli ping` on the stores |
| Requests and limits | measured with `kubectl top` (table below) |
| HPA | gateway, 1 to 3 replicas at 70% CPU. A live run stays on its replica through Traefik's sticky cookie |
| NetworkPolicy | default deny (ingress and egress), then allow DNS, traffic inside the namespace, Traefik to the UI and gateway, and internet egress (80/443, no private ranges) **only for `app=tools`** |
| Rollout | RollingUpdate with `maxUnavailable: 0` (kb: one pod at a time, because two would starve the node); `kubectl rollout undo` restores the previous ReplicaSet |

## Requests and limits (measured)

Measured idle with `kubectl top pods` on 2026-12-03, after the knowledge base was loaded. A request covers the idle use with headroom; a limit covers the peak seen during ingestion, smoke tests and scoring.

| Pod | CPU idle | Memory idle | Request | Limit |
|---|---|---|---|---|
| gateway | 3m | 89–95 Mi | 50m / 192 Mi | 1 / 512 Mi |
| kb | 3m | 498 Mi | 50m / 640 Mi | 1.5 / 1280 Mi |
| scorer-model (llama.cpp, 1 GB model) | 1m | 776 Mi | 100m / 1200 Mi | 2 / 2 Gi |
| analyst | 3m | 71 Mi | 20m / 160 Mi | 500m / 512 Mi |
| ideation, validators, scorer, tools, critic, agentops, verdict | 3m | 42–80 Mi | 10–20m / 80–128 Mi | 300–500m / 192–320 Mi |
| postgres | 9m | 59 Mi | 50m / 96 Mi | 500m / 384 Mi |
| chroma | 1m | 79 Mi | 50m / 128 Mi | 1 / 768 Mi |
| redis | 9m | 11 Mi | 20m / 32 Mi | 200m / 128 Mi |
| ui (nginx) | 1m | 9 Mi | 5m / 16 Mi | 200m / 64 Mi |

The laptop has 4 threads. Requests are kept small so that all pods fit on one node, and the limits stop one busy pod from starving the API server.

## Tests

- **NetworkPolicy:** a call from the gateway pod to `https://api.github.com` is refused (`[Errno 111] Connection refused`). The same call from the tools pod returns 200.
- **Rollout and rollback:** setting `verdict` to a missing image leaves the new pod in ImagePullBackOff. The old pod keeps serving (`maxUnavailable: 0`), and `kubectl rollout undo deploy/verdict` restores the previous image.
