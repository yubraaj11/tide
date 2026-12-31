---
description: "How tide-jobs retries failed background jobs: exponential backoff with jitter, max_tries, explicit Retry, and why job timeouts are final failures."
---

# Retries

On its own, streaQ treats any exception from a task as a final failure. `@tide.task` changes that. It wraps your function so that an exception becomes a retry with exponential backoff, until the task runs out of attempts.

## How it works

On attempt *n* (`ctx["job_try"]`), if the task raises:

- **if *n* < `max_tries`**, the job is re-queued with a delay of `min(max_delay, base_delay × 2^(n−1))`, multiplied by a random factor between 0.5 and 1 (jitter)
- **if *n* = `max_tries`**, the original exception propagates, and the job is stored as `FAILED` with its `repr` as `error`

With the defaults (`base_delay=2`, `max_delay=600`, `max_tries=5`), the delays are about 1–2s, 2–4s, 4–8s, and 8–16s. Attempt 5 is the last.

```python
@tide.task(max_tries=8, base_delay=5, max_delay=300)
async def call_partner_api(ctx, payload: dict) -> dict:
    ...
```

## Options

| Option | Default | Meaning |
|---|---|---|
| `max_tries` | instance `max_tries` (5) | Total attempts, including the first |
| `base_delay` | `2.0` | Seconds before the first retry |
| `max_delay` | `600.0` | Upper bound on any single delay |
| `retries` | `True` | `False` disables the wrapper. The first exception is final. |

## Choosing what to retry

Every `Exception` is retried by default. To retry only transient errors, use the lower-level `with_retries` decorator together with `retries=False`:

```python
from tide import with_retries

@tide.task(retries=False, max_tries=5)
@with_retries(max_tries=5, on=(ConnectionError, TimeoutError))
async def sync_account(ctx, account_id: int) -> None:
    ...   # a ValueError here fails immediately; ConnectionError is retried
```

Keep the `max_tries` values equal. streaQ stops a job when its own `max_tries` is reached, even if the wrapper would retry again.

## Asking for a retry explicitly

Raise `Retry` to choose the delay yourself, for example to honour a `Retry-After` header:

```python
from tide import Retry

@tide.task(max_tries=10)
async def poll_export(ctx, export_id: str) -> str:
    status = await api.export_status(export_id)
    if status == "pending":
        raise Retry(defer=30)     # passed through unchanged, still counts as an attempt
    return status
```

## Things that are *not* retried

- **Timeouts.** A job that exceeds its `timeout` (or the instance `job_timeout`) fails right away. streaQ enforces the timeout outside the task, so the retry wrapper never sees the error. Make `timeout` comfortably larger than the slowest normal run.
- **Cron jobs.** They run once per schedule by default. See [Cron](cron.md).

## Things that use up attempts

A job that is cancelled during a worker shutdown, or redelivered after a crash, also counts as an attempt (`job_try` goes up). Leave enough `max_tries` headroom for this if your workers restart often.
