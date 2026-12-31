---
description: "Chain Python background jobs with tide-jobs continuations: run a follow-up job only after the previous one succeeds."
---

# Continuations

A continuation is a job that should run only after another job succeeds. In Hangfire this is `ContinueJobWith`. In tide-jobs, call `continue_with` as the last step of the parent task:

```python
from tide import continue_with

@tide.task(max_tries=3)
async def generate_report(ctx, report_id: int) -> str:
    path = await build_pdf(report_id)
    await continue_with(ctx, "email_report", report_id)   # by task name
    return path

@tide.task(max_tries=5)
async def email_report(ctx, report_id: int) -> None:
    ...
```

`continue_with(ctx, function_name, *args, **kwargs)` enqueues the follow-up on the same queue, using the worker's own Redis connection, and returns its job id.

## Semantics

- The follow-up is enqueued only if the parent reaches that line. If the parent raises, whether it then retries or fails for good, nothing is enqueued.
- If the parent fails *after* `continue_with` (for example, while building its return value), the follow-up has already been queued. Keep `continue_with` as the last statement.
- A parent that is retried and succeeds on a later attempt enqueues the follow-up once, on the successful attempt.
- To avoid duplicate follow-ups when the parent is redelivered (at-least-once delivery), pass a deterministic id: `await continue_with(ctx, "email_report", report_id, _job_id=f"email-report:{report_id}")`.

`continue_with` takes the task **name**, because it runs inside the worker. Use the `name=` you gave `@tide.task`, or the function name by default.

## Fan-out

Call `continue_with` several times to start parallel follow-ups:

```python
for shard in range(8):
    await continue_with(ctx, "process_shard", batch_id, shard)
```

tide-jobs has no built-in fan-in ("run X when all shards finish"). Track completion yourself, for example with a Redis counter that each shard decrements, where the last shard enqueues X.
