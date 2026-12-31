---
description: "Enqueue tide-jobs background jobs from FastAPI, plain asyncio scripts or any other Python framework, and run workers alongside your microservices."
---

# Integrating with your service

## The one rule

**Producer and worker must agree on three things: the Redis database, the `queue_name`, and the task names.** The easiest way is to define one `Tide` instance in one module and import it from both sides.

```
myservice/
├── jobs.py          # tide = Tide.from_env(); @tide.task ...; WorkerSettings = tide.worker_settings()
├── api.py           # FastAPI app: from myservice.jobs import tide, send_email
└── ...
```

The same image then runs in two roles:

```bash
uv run uvicorn myservice.api:app          # producer
uv run streaq run myservice.jobs:WorkerSettings  # worker
```

## FastAPI producer

Open the Redis pool at startup and close it at shutdown:

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI

from myservice.jobs import tide, send_email
from tide.adapters.api.dashboard import create_dashboard_router
from tide.adapters.api.monitoring import create_monitoring_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    await tide.connect()
    try:
        yield
    finally:
        await tide.close()

app = FastAPI(lifespan=lifespan)
app.include_router(create_monitoring_router(tide))
app.include_router(create_dashboard_router(tide))

@app.post("/signup", status_code=202)
async def signup(user_id: int):
    job_id = await tide.enqueue(send_email, user_id, job_id=f"welcome:{user_id}")
    return {"job_id": job_id}
```

`connect()` is optional, because the pool opens on first use. Calling it at startup makes a bad Redis URL fail at boot rather than on the first request.

## Other frameworks and scripts

`Tide` is plain asyncio and works anywhere you can `await`:

```python
import asyncio
from myservice.jobs import tide

async def main():
    async with tide:
        await tide.enqueue("rebuild_search_index", tenant="acme")

asyncio.run(main())
```

From synchronous code, such as Django views, Flask, or management commands, start an event loop per call: `asyncio.run(...)`. Or use an async view if your framework supports it.

## Producing without the task code

A service can enqueue by **name** without importing the module that defines the task. It only needs a `Tide` with the same Redis settings and `queue_name`:

```python
# gateway service: no task code here
gateway_tide = Tide.from_env()
await gateway_tide.enqueue("billing.charge", invoice_id)
```

The worker that registered `billing.charge` picks it up. A worker that receives a name it doesn't know fails the job with `function 'billing.charge' not found`.

## Several queues

Each `Tide` instance owns one queue. To isolate workloads, for example so slow reports can't starve emails, create one instance per queue and run separate workers:

```python
# myservice/jobs_emails.py
emails = Tide.from_env(queue_name="emails", max_jobs=50)

@emails.task
async def send_email(ctx, ...): ...

WorkerSettings = emails.worker_settings()
```

```python
# myservice/jobs_reports.py
reports = Tide.from_env(queue_name="reports", max_jobs=2, job_timeout=1800)
...
WorkerSettings = reports.worker_settings()
```

```bash
uv run streaq run myservice.jobs_emails:WorkerSettings
uv run streaq run myservice.jobs_reports:WorkerSettings
```

## Several services sharing one Redis

Give each service its own `queue_name` (for example `"orders:queue"`), or its own Redis database (`REDIS_DATABASE`). Otherwise their workers consume each other's jobs and fail them with "Missing function". They also remove each other's cron schedules.

## Testing your tasks

Tasks are ordinary async functions, so unit-test them directly:

```python
async def test_send_email():
    assert await send_email({"job_try": 1, "job_id": "t"}, 42) == "emailed:42"
```

For end-to-end tests against a real Redis, run a worker in-process until the queue is empty:

```python
import anyio

async def run_worker_until_idle(tide):
    async with anyio.create_task_group() as tg:
        await tg.start(tide.worker_settings().run_async)
        while (stats := await tide.stats())["queued"] or stats["in_progress"]:
            await anyio.sleep(0.02)
        tg.cancel_scope.cancel()
```

This doesn't wait for jobs that are waiting to be retried. `tests/conftest.py` in this repository has a version that does.
