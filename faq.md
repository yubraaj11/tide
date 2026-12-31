---
description: "Frequently asked questions about tide-jobs: how it maps to Hangfire, why streaQ, how it compares to Celery, at-least-once delivery, idempotency keys after a worker crash, sync apps and tasks, cancelling jobs, and jobs stuck in queued or not_found."
---

# FAQ

## How does tide-jobs map to Hangfire?

| Hangfire | tide-jobs |
|---|---|
| `BackgroundJob.Enqueue` | `await tide.enqueue(task, ...)` |
| `BackgroundJob.Schedule` | `enqueue(..., delay=...)` / `enqueue(..., run_at=...)` |
| `RecurringJob.AddOrUpdate` | `@tide.cron(...)` |
| `BackgroundJob.ContinueJobWith` | `await continue_with(ctx, ...)` at the end of the parent task |
| `[AutomaticRetry]` | `@tide.task(max_tries=...)`, on by default |
| Dashboard | `create_dashboard_router(tide)` (read-only) |
| Storage (SQL Server, Redis, ...) | Redis only |
| Server | `streaq run module:WorkerSettings` |
| Queues | One `Tide` instance per `queue_name` |
| Batches / batch continuations | Not supported |
| Dashboard actions (requeue, delete) | Not supported. The dashboard is read-only. |
| Job filters / state hooks | Not supported. Wrap your task code instead. |

## Why streaQ?

[streaQ](https://github.com/tastyware/streaq) is async, actively developed, and built on Redis streams. It handles delayed jobs, cron, health reports, and redelivery after a crash. tide-jobs adds the developer-facing layer on top: registration, retries by default, status, continuations, the memory guard, and monitoring.

Versions up to 0.2 used arq, which is now in [maintenance-only mode](https://github.com/python-arq/arq/issues/510). tide-jobs keeps streaQ inside `tide/adapters/queue/` and `Tide.worker_settings()`, so a later change of backend would stay local. See [Upgrading](upgrading.md) or [Migrating from arq](migrate-from-arq.md).

## How does tide-jobs compare to Celery?

Celery is mature and does far more than tide-jobs. Both run jobs in the background, but tide-jobs' tasks are native `async def` coroutines on an asyncio event loop, which suits FastAPI and other asyncio services. Celery's tasks are regular functions run in worker processes or threads, so async code inside them needs a wrapper such as `asyncio.run()`.

tide-jobs' defaults favour durability: jobs survive worker crashes and retry with backoff without extra settings, where Celery needs `acks_late` and per-task retry options for the same behaviour. tide-jobs also has a graceful SIGTERM drain and a [memory guard](deployment.md#oom-resilience) built in, and needs only Redis.

Choose Celery if you need RabbitMQ or SQS, workflows such as chords and groups, rate limiting, a synchronous codebase, or years of production use. tide-jobs is alpha, and streaQ is a small, young project.

## Is a job guaranteed to run exactly once?

No. Jobs run **at least once**. See [delivery guarantees](tasks.md#delivery-guarantees) and make handlers idempotent.

## A worker died after calling an external API. Will the call happen twice?

It can. The job isn't lost: a worker claims a job in Redis and keeps renewing that claim while the job runs. If the worker dies before storing a result, the claim goes stale after 60 seconds and another worker runs the job again. The crash counts as an attempt (see [retries](retries.md)), so leave some headroom in `max_tries`.

Use `ctx["job_id"]` as the idempotency key. It stays the same on every attempt, including redelivery after a crash, while `ctx["job_try"]` goes up each time:

```python
@tide.task(max_tries=5)
async def charge_order(ctx, order_id: str, amount_cents: int) -> str:
    resp = await http.post(
        "https://payments.example.com/v1/charges",
        json={"order_id": order_id, "amount": amount_cents},
        headers={"Idempotency-Key": ctx["job_id"]},  # same on every attempt
    )
    resp.raise_for_status()
    return resp.json()["charge_id"]
```

Enqueue it with a job id based on your own data, so a duplicate request can't create a second job either:

```python
await tide.enqueue(charge_order, order.id, order.total_cents, job_id=f"charge:{order.id}")
```

| Attempt | `job_id` | `job_try` | What happens |
|---|---|---|---|
| 1 | `charge:42` | 1 | The API charges the card, then the worker dies before storing the result |
| | | | The claim goes stale after about 60 seconds |
| 2 | `charge:42` | 2 | Same `Idempotency-Key`, so the provider returns the original charge instead of charging again |

Two caveats:

- The provider honours a key only for as long as it stores it (Stripe keeps keys for at least 24 hours), and tide-jobs deduplicates by `job_id` only while the job or its stored result is still in Redis (`keep_result`).
- If an API has no idempotency keys, record the outcome by `job_id` (or by your own id) in your database and check it at the start of the handler. A small gap remains between the call succeeding and the outcome being recorded, so prefer providers with idempotency keys when a duplicate really matters.

## Can I enqueue from a synchronous app?

Yes. Wrap the call in `asyncio.run(...)`. See [Integrating](integrating.md#other-frameworks-and-scripts).

## Can tasks be synchronous functions?

No, they must be `async def`. Call blocking code with `await asyncio.to_thread(fn, ...)`.

## How do I cancel a job?

tide-jobs doesn't expose cancellation. To stop a job before it starts, make the task check a flag, such as a database row or a Redis key, and return early.

## A job is stuck as `queued` and never runs

- Is a worker running against the same Redis **database** and **`queue_name`**? Check `GET /jobs/health`.
- Does the worker know the task name? Look for `missing function` in the worker logs.
- Is every worker slot busy? Compare `in_progress` with `max_jobs` times the number of workers.

## My job status says `not_found`

Either the id is wrong, or the result expired after `keep_result` seconds (default 3600). Raise `keep_result` if you check status later than that.

## Where is the job history?

Results are kept in Redis for `keep_result` seconds, and the dashboard shows recent ones. For permanent history, write to your own database from inside the task.
