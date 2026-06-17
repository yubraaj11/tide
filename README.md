# 🌊 Tide

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/FastAPI-0.137-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/arq-Redis%20jobs-DC382D?logo=redis&logoColor=white" alt="arq + Redis">
  <img src="https://img.shields.io/badge/Redis-durable%20queue-DC382D?logo=redis&logoColor=white" alt="Redis">
  <img src="https://img.shields.io/badge/async-asyncio-1f6feb?logo=python&logoColor=white" alt="asyncio">
  <img src="https://img.shields.io/badge/uv-managed-DE5FE9?logo=uv&logoColor=white" alt="uv">
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker">
  <img src="https://img.shields.io/badge/Kubernetes-OOM%20resilient-326CE5?logo=kubernetes&logoColor=white" alt="Kubernetes">
  <img src="https://img.shields.io/badge/delivery-at%20least%20once-success" alt="at-least-once delivery">
</p>

Durable, OOM-resilient background job processing for Python — a Hangfire-style
job system built on [arq](https://arq-docs.helpmanual.io/) and Redis, exposed
through a small code API (the `Tide` object) and organized with a hexagonal
(ports & adapters) core.

Jobs are serialized to Redis **before** they run, so they survive worker
crashes, deploys, and pod restarts. Failed jobs retry with exponential backoff;
in-flight jobs on a terminating worker are re-queued, never lost.

```python
from tide import Tide

tide = Tide(redis_dsn="redis://localhost")

@tide.task(max_tries=5)
async def send_email(ctx, user_id: int) -> str:
    ...

await tide.enqueue(send_email, 42, delay=60)   # producer
WorkerSettings = tide.worker_settings()          # worker entrypoint
```

---

## Features

| Capability | How |
|---|---|
| **Fire-and-forget + retries** | Enqueue and forget; failures retry with exponential backoff + jitter, then dead-letter as a failed result. |
| **Delayed jobs** | Run after a delay (`delay=`) or at an absolute time (`run_at=`). |
| **Recurring (cron) jobs** | Cron-scheduled tasks; a per-job lock prevents double-firing across workers. |
| **Continuations** | Enqueue job B only after job A succeeds. |
| **Idempotent enqueue** | Reusing a `job_id` is a no-op, so retries of the *enqueue* call don't duplicate work. |
| **Monitoring** | HTTP endpoints for job status, queue depth, and worker health. |
| **OOM resilience** | Proactive graceful recycle before a pod is `OOMKilled`; bounded prefetch and concurrency. |

---

## Architecture

`Tide` is a thin facade over a ports & adapters core: it owns the task registry
and connection, delegates producer calls to the `JobQueuePort`, and builds the
arq `WorkerSettings`. arq/Redis is an implementation detail behind the port.

```
                enqueue                         consume
  producer  ─────────────►  Redis (durable)  ◄────────────  arq worker(s)
  (Tide)        JobQueuePort     queue/results              (tasks run here)
                                    ▲                              │
                                    └────── monitoring ────────────┘
```

- **Facade / public API** — `tide/app.py` (`Tide`).
- **Port** — `tide/ports/output/job_queue.py` (`JobQueuePort`).
- **Adapter** — `tide/adapters/queue/job_queue.py` (`ArqJobQueue`).
- **OOM guard / retries** — `tide/adapters/queue/{memory_guard,retries}.py`.
- **FastAPI integration (optional)** — `tide/adapters/api/monitoring.py`.
- **Example app** — `tide/example/` (shared `Tide` instance + tasks + FastAPI).

---

## Install

```bash
pip install tide          # core library (producer + worker)
pip install "tide[api]"   # + FastAPI monitoring router and the example app
```

## Quickstart (local)

Requires Python 3.14, [uv](https://docs.astral.sh/uv/), and a running Redis.
The repo ships a runnable example under `tide/example/`.

```bash
uv sync --extra api             # install deps (incl. FastAPI for the example)
redis-server &                  # if Redis isn't already running

# terminal 1 — worker (the production entrypoint)
uv run arq tide.example.app.WorkerSettings

# terminal 2 — API
uv run uvicorn tide.example.api:app --reload --port 8000
```

Enqueue and inspect a job:

```bash
curl -X POST "localhost:8000/jobs/example?user_id=5"   # -> {"job_id": "..."}
curl "localhost:8000/jobs/<job_id>"                     # status + result
curl "localhost:8000/jobs/stats"                        # {"queued": N, "deferred": M}
curl "localhost:8000/jobs/health"                       # worker health line
```

Interactive API docs: <http://localhost:8000/docs>.

---

## Defining and enqueuing jobs

Define one `Tide` instance in a module, register tasks on it, and import that
module from both your producer and your worker entrypoint. A task is an async
function whose first argument is arq's `ctx` (it holds `redis`, `job_id`,
`job_try`, ...).

```python
# myapp/jobs.py
from tide import Tide, continue_with

tide = Tide(redis_dsn="redis://localhost", memory_limit_mb=400)

@tide.task(max_tries=5)                       # auto retry with backoff
async def send_welcome_email(ctx, user_id: int) -> str:
    ...
    return f"emailed:{user_id}"

# worker entrypoint — run: arq myapp.jobs.WorkerSettings
WorkerSettings = tide.worker_settings()
```

Enqueue from anywhere (by function reference or by name):

```python
from myapp.jobs import tide, send_welcome_email

await tide.enqueue(send_welcome_email, 42)                 # fire-and-forget
await tide.enqueue(send_welcome_email, 42, delay=60)       # run in 60s
await tide.enqueue(send_welcome_email, 42, run_at=when)    # run at a datetime
await tide.enqueue(send_welcome_email, 42, job_id="welcome-42")  # idempotent
await tide.enqueue("send_welcome_email", 42)               # by name also works

info = await tide.get_status("welcome-42")  # JobInfo(state=..., result=..., error=...)
```

`Tide` opens the Redis connection lazily; call `await tide.connect()` / `await
tide.close()` explicitly, or use it as an async context manager.

### Retries

arq treats a plain exception as a terminal failure. `@tide.task` wraps the
function so failures retry with exponential backoff + jitter up to `max_tries`
(falling back to the instance default), after which the original exception
propagates and the job is recorded as failed. Pass `retries=False` to opt out.

### Continuations

Call `continue_with` at the end of a task body — the follow-up is enqueued only
if the task reaches that point (i.e. only on success):

```python
@tide.task(max_tries=3)
async def generate_report(ctx, report_id: int) -> str:
    ...
    await continue_with(ctx, "email_report", report_id)
    return f"generated:{report_id}"
```

### Recurring (cron) jobs

```python
@tide.cron(hour=2, minute=0)   # daily at 02:00; unique across workers
async def nightly_cleanup(ctx) -> None:
    ...
```

### FastAPI monitoring (optional)

```python
from fastapi import FastAPI
from tide.adapters.api.monitoring import create_monitoring_router

app = FastAPI()
app.include_router(create_monitoring_router(tide))  # /jobs/health, /jobs/stats, /jobs/{id}
```

---

## Configuration

Set via environment variables (see `.env_example`). Read once at startup.

| Variable | Default | Description |
|---|---|---|
| `REDIS_DSN` | – | Full Redis URL; overrides the discrete fields below. |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DATABASE` / `REDIS_PASSWORD` | `localhost` / `6379` / `0` / – | Redis connection. |
| `WORKER_MAX_JOBS` | `10` | Max concurrent jobs per worker process. |
| `WORKER_JOB_TIMEOUT` | `300` | Seconds before a single job is cancelled. |
| `WORKER_MAX_TRIES` | `5` | Total attempts per job before it is failed. |
| `WORKER_QUEUE_READ_LIMIT` | `100` | Cap on jobs pulled from Redis at once (bounds memory). |
| `WORKER_KEEP_RESULT` | `3600` | Seconds job results are retained in Redis. |
| `WORKER_MEMORY_LIMIT_MB` | `0` | Soft RSS limit for the OOM guard; `0` disables. |

---

## OOM resilience

A pod is `OOMKilled` (SIGKILL — no cleanup, in-flight job lost mid-execution)
when it exceeds its memory limit. Tide reduces the blast radius:

1. **Proactive recycle** — set `WORKER_MEMORY_LIMIT_MB` *below* the pod's memory
   limit. When the worker's RSS crosses it, the worker sends itself SIGTERM and
   arq drains gracefully: it stops fetching, and in-flight jobs are cancelled and
   **re-queued**. The pod exits cleanly and Kubernetes restarts it with fresh
   memory. A hard, work-losing kill becomes a clean, work-preserving recycle.
2. **Bounded intake** — `WORKER_QUEUE_READ_LIMIT` and `WORKER_MAX_JOBS` cap how
   much work is pulled into memory at once.
3. **Durability** — because jobs live in Redis, even a hard kill loses no
   accepted work; the job is redelivered and retried.

> This cannot make a single runaway job fit in RAM. Size the soft limit with
> headroom for one job's peak above steady state (e.g. soft `400` under a
> `512Mi` hard limit), and set `terminationGracePeriodSeconds` > `WORKER_JOB_TIMEOUT`
> so a drain can finish.

Jobs are **at-least-once**: a worker killed mid-job causes a redelivery, so
**task handlers should be idempotent**.

---

## Deployment

One image, two roles:

```bash
docker build -t tide:latest .
```

- **API** uses the image's default command (uvicorn).
- **Worker** overrides it: `arq tide.example.app.WorkerSettings`.

Kubernetes manifests are in `deploy/` (`api.yaml`, `worker.yaml`). The worker
manifest wires the OOM-resilience pieces: memory requests/limits, the soft
`WORKER_MEMORY_LIMIT_MB`, a `terminationGracePeriodSeconds` longer than the job
timeout, and an `arq --check` liveness probe.

```bash
kubectl apply -f deploy/
```

> You must provide a Redis instance reachable at the `REDIS_HOST` the manifests
> use (`redis`). For durability across a Redis restart, enable Redis persistence
> (AOF/RDB).

---

## Project layout

```
tide/
├── __init__.py                     # public API: Tide, with_retries, continue_with, ...
├── app.py                          # Tide facade (the code API)
├── core/
│   ├── config.py                   # Settings (env-driven, used by the example)
│   └── logging_config.py
├── domain/models/jobs.py           # JobState, JobInfo
├── ports/output/job_queue.py       # JobQueuePort (the contract)
├── adapters/
│   ├── api/monitoring.py           # create_monitoring_router(tide)  [needs fastapi]
│   └── queue/
│       ├── job_queue.py            # ArqJobQueue (port implementation)
│       ├── retries.py              # with_retries, continue_with
│       ├── memory_guard.py         # OOM guard
│       └── redis_settings.py
└── example/                        # runnable demo (replace with your own app)
    ├── app.py                      #   shared Tide instance + tasks + WorkerSettings
    └── api.py                      #   FastAPI app
deploy/                             # Kubernetes manifests
```

---

## Notes

- The monitoring layer is JSON endpoints, not a visual dashboard.
- `tide/example/` is a runnable demo — replace it with your own app and tasks.
- FastAPI/uvicorn are an optional `api` extra; the core library (producer +
  worker) doesn't depend on them.
