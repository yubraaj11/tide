---
description: "Frequently asked questions about Tide: how it maps to Hangfire, why arq, at-least-once delivery, sync apps and tasks, cancelling jobs, and jobs stuck in queued or not_found."
---

# FAQ

## How does Tide map to Hangfire?

| Hangfire | Tide |
|---|---|
| `BackgroundJob.Enqueue` | `await tide.enqueue(task, ...)` |
| `BackgroundJob.Schedule` | `enqueue(..., delay=...)` / `enqueue(..., run_at=...)` |
| `RecurringJob.AddOrUpdate` | `@tide.cron(...)` |
| `BackgroundJob.ContinueJobWith` | `await continue_with(ctx, ...)` at the end of the parent task |
| `[AutomaticRetry]` | `@tide.task(max_tries=...)`, on by default |
| Dashboard | `create_dashboard_router(tide)` (read-only) |
| Storage (SQL Server, Redis, ...) | Redis only |
| Server | `arq module.WorkerSettings` |
| Queues | One `Tide` instance per `queue_name` |
| Batches / batch continuations | Not supported |
| Dashboard actions (requeue, delete) | Not supported. The dashboard is read-only. |
| Job filters / state hooks | Not supported. Wrap your task code instead. |

## Why arq?

arq is small, fully async, and Redis-native. It already handles delayed jobs, cron uniqueness, health checks, and redelivery. Tide adds the developer-facing layer on top: registration, retries by default, status, continuations, the memory guard, and monitoring.

One caveat: arq's maintainers have put it in [maintenance-only mode](https://github.com/python-arq/arq/issues/510). It still works and gets fixes, but it isn't gaining features. Tide confines arq to `tide/adapters/queue/`, behind `JobQueuePort`, so swapping the backend later would touch only that layer and `Tide.worker_settings()`.

## Is a job guaranteed to run exactly once?

No. Jobs run **at least once**. See [delivery guarantees](tasks.md#delivery-guarantees) and make handlers idempotent.

## Can I enqueue from a synchronous app?

Yes. Wrap the call in `asyncio.run(...)`. See [Integrating](integrating.md#other-frameworks-and-scripts).

## Can tasks be synchronous functions?

No, they must be `async def`. Call blocking code with `await asyncio.to_thread(fn, ...)`.

## How do I cancel a job?

Tide doesn't expose cancellation. To stop a job before it starts, make the task check a flag, such as a database row or a Redis key, and return early.

## A job is stuck as `queued` and never runs

- Is a worker running against the same Redis **database** and **`queue_name`**? Check `GET /jobs/health`.
- Does the worker know the task name? Look for `function '...' not found` in the worker logs.
- Is every worker slot busy? Compare `in_progress` with `max_jobs` times the number of workers.

## My job status says `not_found`

Either the id is wrong, or the result expired after `keep_result` seconds (default 3600). Raise `keep_result` if you check status later than that.

## Where is the job history?

Results are kept in Redis for `keep_result` seconds, and the dashboard shows recent ones. For permanent history, write to your own database from inside the task.
