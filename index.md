---
title: "Durable background jobs for Python microservices"
description: "tide-jobs is a Hangfire-style background job library for Python microservices, built on streaQ and Redis: durable jobs, retries with backoff, cron, continuations, OOM-resilient workers and a live dashboard."
---

# tide-jobs

![tide-jobs: durable background jobs for Python microservices](assets/home-banner-light.svg)
![tide-jobs: durable background jobs for Python microservices](assets/home-banner-dark.svg)

**tide-jobs is a library for durable background jobs in Python microservices.** It is built on [streaQ](https://streaq.readthedocs.io/) and Redis and borrows Hangfire's ideas.

You define async functions as tasks, enqueue them from any service, and run them in one or more worker processes. Jobs are written to Redis before they run, so a crashed worker, a deploy, or a pod restart doesn't lose them.

```python
from tide import Tide

tide = Tide.from_env()                     # REDIS_* / WORKER_* env vars

@tide.task(max_tries=5)
async def send_email(ctx, user_id: int) -> str:
    ...
    return f"sent:{user_id}"

# producer (e.g. inside a FastAPI handler)
await tide.enqueue(send_email, 42, delay=60)

# worker entrypoint: `uv run streaq run myapp.jobs:WorkerSettings`
WorkerSettings = tide.worker_settings()
```

## What you get

| Capability | How |
|---|---|
| Fire-and-forget jobs | `await tide.enqueue(task, ...)` |
| Automatic retries | Exponential backoff with jitter, then the job is marked failed ([Retries](retries.md)) |
| Delayed / scheduled jobs | `delay=` seconds or `run_at=` datetime |
| Recurring jobs | `@tide.cron(hour=2, minute=0)`, which fires once across all workers ([Cron](cron.md)) |
| Continuations | Run job B only after job A succeeds ([Continuations](continuations.md)) |
| Idempotent enqueue | Re-enqueuing with the same `job_id` is a no-op |
| Monitoring | JSON endpoints and a read-only HTML dashboard ([Monitoring](monitoring.md)) |
| OOM resilience | The worker recycles itself before Kubernetes OOM-kills it, and lets in-flight jobs finish on shutdown ([Deployment](deployment.md)) |

## When to use tide-jobs

tide-jobs is a good fit when:

- your services are async Python (FastAPI, Starlette, aiohttp, or plain asyncio)
- you already run Redis, or are happy to
- you want jobs to survive restarts, with retries, without running a separate broker such as RabbitMQ

tide-jobs is a poor fit when:

- your code is synchronous or CPU-bound. Tasks run on an asyncio event loop. Blocking calls stall every job on that worker unless you offload them with `asyncio.to_thread`.
- you need exactly-once execution. tide-jobs delivers **at least once**: a job can run again after a crash, so [handlers must be idempotent](tasks.md#idempotent-handlers).
- you need workflow features: fan-in, batches, or job chains with complex branching.

## Next steps

- [Getting started](getting-started.md): get a worker running in five minutes.
- [Integrating with your service](integrating.md): how producers and workers fit into a microservice codebase.
- [Deployment](deployment.md): Docker, Kubernetes, and tuning memory limits.
