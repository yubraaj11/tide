---
description: "Deploy tide-jobs workers with Docker, Docker Compose and Kubernetes: graceful shutdown on SIGTERM, memory guard against OOM kills, sizing and a production checklist."
---

# Deployment and OOM resilience

## One image, two roles

The repository's `Dockerfile` builds a single image. The command decides the role:

| Role | Command |
|---|---|
| API / producer | `uvicorn tide.example.api:app --host 0.0.0.0 --port 8000` (the image default) |
| Worker | `streaq run tide.example.app:WorkerSettings` |

For your own service, swap in your module paths, for example `streaq run myservice.jobs:WorkerSettings`. Inside the image, commands run without `uv run`, because the Dockerfile puts the uv-managed virtualenv on `PATH`.

### Building your own image with uv

Install the locked dependencies in one layer and your code in another, so code changes rebuild quickly:

```dockerfile
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-project --no-dev

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

CMD ["uvicorn", "myservice.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

Run the worker role with `command: ["streaq", "run", "myservice.jobs:WorkerSettings"]`.

Scale producers and workers independently. Workers coordinate only through Redis, so you can run as many as you like.

## Docker Compose

```bash
docker compose up --build              # redis + api + worker
TIDE_API_PORT=8080 docker compose up   # if port 8000 is taken
```

The compose file turns on Redis persistence, sets a 400 MB memory guard, and gives the worker a 25-second graceful shutdown.

## Kubernetes

Manifests are in `deploy/`:

| File | Contents |
|---|---|
| `redis.yaml` | A single-replica Redis with AOF on, **for development only** (it uses `emptyDir` storage) |
| `api.yaml` | API Deployment and Service, with `/healthz` probes |
| `worker.yaml` | Worker Deployment with the OOM-resilience settings described below |

```bash
docker build -t tide:latest .
# kind:     kind load docker-image tide:latest
# minikube: minikube image load tide:latest
kubectl apply -f deploy/
```

In production, push the image to a registry, set `image:` to the registry path, and point `REDIS_HOST` or `REDIS_DSN` at a managed or replicated Redis. Store the DSN in a Secret.

## Graceful shutdown

Kubernetes sends SIGTERM when it stops a pod: on deploys, scale-downs, and node drains. What happens next depends on `shutdown_grace` (`WORKER_SHUTDOWN_GRACE`):

| `shutdown_grace` | On SIGTERM |
|---|---|
| `0` (default) | In-flight jobs are cancelled at once and re-queued. Each cancel uses up one attempt. |
| `N > 0` | The worker stops taking new jobs, waits up to *N* seconds for in-flight jobs to finish, then cancels and re-queues whatever is left |

Set `terminationGracePeriodSeconds` **higher** than `shutdown_grace`, or Kubernetes sends SIGKILL in the middle of the drain. `deploy/worker.yaml` uses `WORKER_SHUTDOWN_GRACE=300` (the job timeout) and `terminationGracePeriodSeconds: 330`.

## OOM resilience

When a container goes over its memory limit, the kernel kills it with SIGKILL. There is no cleanup, and every in-flight job dies mid-run. Redis still holds those jobs, so another worker picks them up, but only after about 60 seconds without a sign of life from the old one. tide-jobs turns that hard kill into a clean recycle:

1. **Memory guard.** Set `memory_limit_mb` (`WORKER_MEMORY_LIMIT_MB`) below the container limit. After each job, the worker checks its own resident memory (RSS). When RSS crosses the soft limit, the worker sends itself SIGTERM, drains as described above, and exits. Kubernetes restarts it with fresh memory.
2. **Bounded intake.** `max_jobs` caps how many jobs run at once, and a worker never takes a job from Redis before it has a free slot for it.
3. **Durability.** Even after a hard kill, accepted work isn't lost. It's redelivered and retried.

### Sizing

```
container memory limit        512Mi   (hard: exceeding it means OOMKilled)
WORKER_MEMORY_LIMIT_MB        400     (soft: about 80%)
headroom                      ~110Mi  (must fit the largest single job's growth)
```

- The guard checks memory **after a job ends**, so the headroom has to absorb whatever the running jobs allocate before that check. With `max_jobs=10`, that's up to 10 jobs at once.
- During a drain the worker takes no new jobs, but the jobs already running keep their memory. Keep `shutdown_grace` short when individual jobs can grow large.
- The guard can't make a single job fit in RAM if that job needs more than the limit. Lower `max_jobs`, give the pod more memory, or stream the data instead of loading it all.

### Liveness probe

`deploy/worker.yaml` runs a short Python command that calls `tide.health()`. It exits non-zero when no worker on the queue has written its health line to Redis in the last 60 seconds. The check covers the queue as a whole: with several replicas, one stuck worker goes unnoticed while the others report.

## Production checklist

- [ ] Redis has persistence on, `maxmemory-policy noeviction`, and isn't publicly reachable
- [ ] `REDIS_DSN` comes from a Secret
- [ ] Task handlers are idempotent ([why](tasks.md#idempotent-handlers))
- [ ] `job_timeout` is comfortably above the slowest normal run
- [ ] `WORKER_MEMORY_LIMIT_MB` is about 80% of the container memory limit
- [ ] `WORKER_SHUTDOWN_GRACE` < `terminationGracePeriodSeconds`
- [ ] The dashboard and monitoring routes are behind authentication
- [ ] An alert fires when `/jobs/health` returns 503, or `stats()["queued"]` keeps growing
