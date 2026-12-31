---
title: "Migrate from arq to a maintained async job queue"
description: "arq is in maintenance-only mode. Move an arq project to tide-jobs: side-by-side code, a mapping of WorkerSettings, cron, Retry and enqueue_job, and how to move queued jobs."
---

# Migrating from arq

[arq is in maintenance-only mode](https://github.com/python-arq/arq/issues/510): critical security fixes only, no work on other fixes. tide-jobs is a close match if you want to keep arq's style, with `async def` tasks, a `ctx` argument and Redis. It adds automatic retries, a job status API and a dashboard, and runs on [streaQ](https://github.com/tastyware/streaq), which is actively developed.

It needs Python 3.11+ and **Redis 7.0+**.

## Before and after

**arq:**

```python
from arq import create_pool, cron
from arq.connections import RedisSettings

async def send_email(ctx, user_id: int):
    ...

async def cleanup(ctx):
    ...

class WorkerSettings:
    functions = [send_email]
    cron_jobs = [cron(cleanup, hour=2, minute=0)]
    redis_settings = RedisSettings(host="redis")

# producer
redis = await create_pool(RedisSettings(host="redis"))
await redis.enqueue_job("send_email", 42, _defer_by=60)
```

**tide-jobs:**

```python
from tide import Tide

tide = Tide(redis_dsn="redis://redis:6379/0")

@tide.task
async def send_email(ctx, user_id: int):
    ...

@tide.cron(hour=2, minute=0)
async def cleanup(ctx):
    ...

WorkerSettings = tide.worker_settings()

# producer
await tide.enqueue(send_email, 42, delay=60)
```

Start the worker with `streaq run myapp.jobs:WorkerSettings` instead of `arq myapp.jobs.WorkerSettings`.

## Mapping

| arq | tide-jobs |
|---|---|
| `functions = [...]`, `func(...)` | `@tide.task(...)` |
| `cron(f, hour=2, minute=0)` | `@tide.cron(hour=2, minute=0)`. Same fields and the same rule: unset fields match any value. |
| `enqueue_job("f", ...)` | `tide.enqueue(f, ...)` or `tide.enqueue("f", ...)` |
| `_job_id`, `_defer_by`, `_defer_until` | `job_id`, `delay`, `run_at` |
| `_queue_name` | One `Tide` instance per `queue_name` |
| `raise Retry(defer=30)` | The same, with `from tide import Retry` |
| `max_jobs`, `job_timeout`, `max_tries`, `keep_result` | The same names on `Tide(...)`. The last three also have per-task overrides. |
| `job_completion_wait` | `shutdown_grace` |
| `Job(...).status()` / `.result_info()` | `tide.get_status(job_id)` / `tide.get_job(job_id)` |
| `ctx["job_id"]`, `ctx["job_try"]` | The same |
| `ctx["redis"].enqueue_job(...)` inside a task | `continue_with(ctx, "name", ...)` |

## What works differently

- **Exceptions are retried by default**, with exponential backoff and up to 5 attempts. arq fails a job on its first exception. Use `@tide.task(retries=False)` to keep arq's behaviour.
- **Results come back as text.** `get_status` returns the `repr()` of the return value, and there is no `await job.result()`. Store data that callers need in your database.
- **A task that blocks the event loop for more than 60 seconds runs twice.** Move blocking calls to `asyncio.to_thread` ([details](tasks.md#long-or-blocking-work)).

## Not available

- Custom `on_startup`, `on_shutdown`, `on_job_start` and `on_job_end` hooks. Create shared clients lazily at module level instead.
- `Job.abort()`
- Custom serializers. Jobs are pickled.
- `run_at_startup` for cron jobs
- Redis Sentinel

If you depend on one of these, look at using streaQ directly, or at [SAQ](https://github.com/tobymao/saq).

## Move queued jobs

arq and tide-jobs use different Redis keys, so both can run against the same Redis while you switch. The [upgrade guide](upgrading.md#move-the-queued-jobs) shows how to let the old workers finish, and has a script that copies queued jobs over. Both work for any arq project: use your arq queue name, and make sure each task is registered in tide-jobs under the name arq used.
