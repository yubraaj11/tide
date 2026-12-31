---
description: "Define tide-jobs tasks with @tide.task, enqueue them by reference or by name, schedule with delay or run_at, deduplicate with job ids, and write idempotent handlers."
---

# Tasks and enqueuing

## Defining tasks

```python
@tide.task                                   # all defaults
async def ping(ctx) -> str:
    return "pong"

@tide.task(
    name="billing.charge",   # registered name (default: function __name__)
    max_tries=3,             # total attempts (default: the Tide instance's max_tries)
    base_delay=2.0,          # first retry delay in seconds (doubles each attempt)
    max_delay=600.0,         # cap on the retry delay
    retries=True,            # False = fail on the first exception
    timeout=30,              # seconds, overrides the instance job_timeout
    keep_result=86400,       # seconds to keep the result, overrides the instance keep_result
)
async def charge(ctx, invoice_id: str) -> dict:
    ...
```

Rules:

- A task must be `async def`, and its first parameter is `ctx`.
- The decorator returns your original function, unchanged, so you can still call it directly in tests: `await charge({"job_try": 1}, "inv-1")`.
- Task names must be unique per `Tide` instance. The worker finds a job's code by its name. If a producer enqueues a name the worker doesn't know, the job fails with `Missing function ...!`.

## Enqueuing

```python
job_id = await tide.enqueue(charge, "inv-1")              # by reference
job_id = await tide.enqueue("billing.charge", "inv-1")    # by name (no import needed)
job_id = await tide.enqueue(charge, invoice_id="inv-1")   # keyword arguments work too
```

Enqueuing by name lets a service that doesn't contain the task code (an API gateway, for example) put work on the queue. The service only needs the name and the Redis settings.

`enqueue` returns the job id as a string, or `None` when the job was [deduplicated](#idempotent-enqueue).

!!! warning "Reserved keyword arguments"
    `job_id`, `delay`, and `run_at` are options of `enqueue` itself, so you can't pass them through to your task. `task`, `function`, and `fn_name` are taken as well.

### Arguments must be picklable

streaQ serializes arguments and results with `pickle`. Primitives, dicts, lists, dataclasses, and datetimes all work. Open connections, file handles, and lambdas don't. Pass ids rather than ORM objects, and load fresh data inside the task. A job whose result can't be pickled is stored as `FAILED`.

### Delayed and scheduled jobs

```python
await tide.enqueue(charge, "inv-1", delay=60)                       # in 60 seconds
await tide.enqueue(charge, "inv-1", run_at=datetime(2027, 1, 1, tzinfo=UTC))  # at a time
```

Use timezone-aware datetimes for `run_at`.

### Idempotent enqueue

```python
await tide.enqueue(charge, "inv-1", job_id="charge:inv-1")   # -> "charge:inv-1"
await tide.enqueue(charge, "inv-1", job_id="charge:inv-1")   # -> None (already exists)
```

A job id is "taken" while the job is waiting or running, and also while its result is kept (`keep_result`, one hour by default). After the result expires, the same id can be enqueued again. Derive ids from your business keys when a request may be retried, for example by HTTP clients or message consumers.

## Job status

```python
info = await tide.get_status(job_id)
info.state    # JobState.DEFERRED | QUEUED | IN_PROGRESS | SUCCEEDED | FAILED | NOT_FOUND
info.result   # repr() of the return value when SUCCEEDED
info.error    # repr() of the exception when FAILED
```

`NOT_FOUND` means the id is unknown or its result has expired.

## Delivery guarantees

tide-jobs delivers jobs **at least once**. A job can run more than once when:

- a worker is killed (OOM, node failure) while running the job. Another worker picks it up after about 60 seconds.
- a task blocks the event loop for more than 60 seconds. The worker then looks dead, and another one starts the same job. See [below](#long-or-blocking-work).
- a graceful shutdown runs out of time (`shutdown_grace`). The job is cancelled and re-queued.
- a task does its side effect and then raises. The retry repeats the side effect.

### Idempotent handlers

Write tasks so that running them twice has the same effect as running them once:

```python
@tide.task(max_tries=5)
async def send_receipt(ctx, order_id: str) -> None:
    if await receipts.already_sent(order_id):     # check first
        return
    await mailer.send(...)
    await receipts.mark_sent(order_id)            # record after
```

Common techniques are unique constraints, upserts, "already processed" markers, and idempotency keys for external APIs (for example, Stripe's `Idempotency-Key`).

## Long or blocking work

Tasks share one event loop per worker process, and up to `max_jobs` run concurrently. Don't block that loop. It stalls every other job on the worker, and after 60 seconds other workers assume this one is dead and **run its jobs a second time**. Move blocking work to a thread:

```python
@tide.task
async def thumbnail(ctx, path: str) -> str:
    return await asyncio.to_thread(make_thumbnail_sync, path)   # CPU/blocking work in a thread
```

For heavy CPU work, run more worker processes or pods rather than raising `max_jobs`.
