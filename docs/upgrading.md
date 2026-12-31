---
title: "Upgrade tide-jobs from 0.2 (arq) to 0.3 (streaQ)"
description: "Upgrade tide-jobs from 0.2 to 0.3 without losing jobs: move from arq to streaQ and Redis 7, drain or move the old queue, and update code, workers and probes."
---

# Upgrading from 0.2 to 0.3

Version 0.3 replaces arq, which is in [maintenance-only mode](https://github.com/python-arq/arq/issues/510), with [streaQ](https://github.com/tastyware/streaq). `@tide.task`, `tide.enqueue` and the monitoring API work as before. What changes is the worker command, a few options, and how jobs are stored in Redis.

**Version 0.3 can't see jobs queued by 0.2.** Plan for that with one of the two options [below](#move-the-queued-jobs).

## Before you start

- **Redis 7.0 or newer** is required. Check with `redis-cli info server | grep redis_version`. If you use ACLs, or a managed Redis that restricts commands, the user needs `FUNCTION` and `FCALL`.
- **Look for blocking code in your tasks.** A task that blocks the event loop for more than 60 seconds is now run a second time by another worker. Wrap such calls in `asyncio.to_thread` ([details](tasks.md#long-or-blocking-work)).

## Change your code

| 0.2 | 0.3 |
|---|---|
| `arq myapp.jobs.WorkerSettings` | `streaq run myapp.jobs:WorkerSettings` (note the colon) |
| `arq myapp.jobs.WorkerSettings --check` | Call `tide.health()`, as in [`deploy/worker.yaml`](https://github.com/yubraaj11/tide-jobs/blob/main/deploy/worker.yaml) |
| `from arq.worker import Retry` | `from tide import Retry` |
| `Tide(redis_settings=RedisSettings(...))` | `Tide(redis_dsn="redis://...")`. Sentinel isn't supported. |
| `Tide(queue_read_limit=...)`, `WORKER_QUEUE_READ_LIMIT` | Remove it. Workers only take a job when they have a free slot. |
| `@tide.cron(run_at_startup=True)` | Remove it, and enqueue a normal task when your service starts |
| `@tide.cron(unique=...)`, `microsecond=` | Remove them. Cron jobs always fire once across all workers. |
| `ctx["enqueue_time"]` | `(await tide.get_job(ctx["job_id"])).enqueue_time` |
| `ctx["redis"]` (redis-py, returns bytes) | `ctx["redis"]` ([coredis](https://coredis.readthedocs.io/), returns strings) |
| `ctx["redis"].enqueue_job("name", ...)` | `continue_with(ctx, "name", ...)` |
| Default `queue_name` of `arq:queue` | Default `queue_name` of `tide` |

`arq` is no longer installed with tide-jobs. If your own code imports it, or `redis`, add them to your dependencies.

## Move the queued jobs

The two versions use different Redis keys, so they can share one Redis database without touching each other's jobs.

### Option 1: let the old workers finish

This is the simplest way if your jobs are due within minutes or hours.

1. Deploy 0.3 workers **next to** the 0.2 workers.
2. Deploy your producers with 0.3. New jobs now go to the new queue.
3. Wait until the old queue is empty: `redis-cli zcard arq:queue` returns `0`. Use your own `queue_name` if you set one.
4. Remove the 0.2 workers.

While both run, keep three things in mind:

- **Cron jobs fire on both.** Switch over between two runs, or remove the crons from the 0.2 build first.
- **`job_id` deduplication doesn't cover both queues.** The same id can be queued once in each.
- **Producers on 0.3 report old jobs as `not_found`.**

### Option 2: move them with a script

Use this if jobs are scheduled far ahead, or if you can stop all workers for a moment.

1. Stop the 0.2 producers and workers, and give the workers time to exit.
2. Run this once, in an environment that has your 0.3 code:

    ```python
    # move_jobs.py    run with: uv run --with arq python move_jobs.py
    import asyncio
    from datetime import UTC, datetime

    from arq import create_pool
    from arq.connections import RedisSettings
    from myapp.jobs import tide

    async def main():
        old = await create_pool(RedisSettings.from_dsn("redis://localhost:6379/0"))
        async with tide:
            for job in await old.queued_jobs(queue_name="arq:queue"):
                run_at = datetime.fromtimestamp(job.score / 1000, tz=UTC)
                new_id = await tide.enqueue(
                    job.function, *job.args, job_id=job.job_id, run_at=run_at, **job.kwargs
                )
                print(job.job_id, "moved" if new_id else "already there")
        await old.aclose()

    asyncio.run(main())
    ```

3. Start the 0.3 workers and producers.

Jobs keep their id, arguments and scheduled time, and start again at attempt 1. Because the ids stay the same, running the script twice doesn't duplicate jobs that are still queued. The old jobs stay in Redis untouched until you delete them, so **don't start 0.2 workers again** after this, or they will run the same jobs.

## What behaves differently

| | 0.2 | 0.3 |
|---|---|---|
| Job redelivered after a hard kill | After `job_timeout` + 10 seconds | After about 60 seconds |
| Cron run missed while no worker was up | Skipped | Runs once, late |
| Next run of each cron job | Not visible | Counts as `deferred`, and is listed with the waiting jobs |
| Cron job removed or renamed in code | Gone at once | Gone when the next worker starts |

Workers exit when they lose their Redis connection, so run them under something that restarts them: Kubernetes, or `restart:` in Compose.

## Roll back

Go back to your 0.2 images. Jobs still in `arq:queue` are picked up again, including any you copied with the script. Jobs queued by 0.3 stay in the new queue until you run 0.3 workers again.
