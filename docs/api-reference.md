---
description: "Reference for Tide's public Python API: the Tide class, task and cron decorators, producer methods, JobInfo, JobRecord, JobState and FastAPI routers."
---

# API reference

```python
from tide import Tide, JobInfo, JobRecord, JobState, continue_with, with_retries
from tide.adapters.api.monitoring import create_monitoring_router   # needs [api]
from tide.adapters.api.dashboard import create_dashboard_router     # needs [api]
```

## `Tide`

```python
Tide(
    *,
    redis_settings: RedisSettings | None = None,
    redis_dsn: str | None = None,
    max_jobs: int = 10,
    job_timeout: int = 300,
    max_tries: int = 5,
    queue_read_limit: int = 100,
    keep_result: int = 3600,
    memory_limit_mb: int = 0,
    shutdown_grace: int = 0,
    queue_name: str = "arq:queue",
)
```

Without `redis_settings` or `redis_dsn`, it connects to `localhost:6379`, database 0. See [Configuration](configuration.md) for what each option does.

### `Tide.from_env(**overrides) -> Tide`

Builds an instance from the `REDIS_*` and `WORKER_*` environment variables. Keyword arguments override them.

### Registration

| Method | Description |
|---|---|
| `@tide.task` / `@tide.task(name=, max_tries=, base_delay=2.0, max_delay=600.0, retries=True, timeout=, keep_result=)` | Register a task. Returns the original function. |
| `@tide.cron(name=, **schedule)` | Register a recurring task. `schedule` takes arq's `cron` arguments. |
| `tide.worker_settings() -> type` | Build the arq `WorkerSettings` class. Raises `RuntimeError` if nothing is registered. |

### Producer methods (async)

| Method | Returns |
|---|---|
| `enqueue(task, *args, job_id=None, delay=None, run_at=None, **kwargs)` | Job id, or `None` if deduplicated. `task` is a registered function or a name. Raises `TypeError` for an unregistered callable. |
| `get_status(job_id)` | `JobInfo` |
| `get_job(job_id)` | `JobRecord` with function, attempt, times, and result or error; `None` if the job is unknown or its result expired |
| `stats()` | `{"queued": int, "deferred": int, "in_progress": int}` |
| `health()` | The worker's last health line, or `None` |
| `queued_jobs(limit=50)` | `list[JobRecord]`, soonest first |
| `recent_results(limit=50)` | `list[JobRecord]`, newest first |
| `connect()` / `close()` | Open or close the Redis pool. The pool also opens on first use. |
| `async with tide:` | Runs `connect()` on entry and `close()` on exit |

## Models

```python
class JobState(str, Enum):
    DEFERRED, QUEUED, IN_PROGRESS, SUCCEEDED, FAILED, NOT_FOUND

@dataclass(frozen=True)
class JobInfo:
    job_id: str
    state: JobState
    result: str | None = None     # repr of the return value (SUCCEEDED)
    error: str | None = None      # repr of the exception (FAILED)

@dataclass(frozen=True)
class JobRecord:
    job_id: str
    function: str
    state: JobState
    job_try: int | None = None
    enqueue_time: datetime | None = None
    scheduled_at: datetime | None = None   # queued jobs
    finish_time: datetime | None = None    # finished jobs
    result: str | None = None
    error: str | None = None
```

## Helpers

### `await continue_with(ctx, function, *args, **kwargs) -> str | None`

Call this inside a task to enqueue a follow-up job by name on the same queue. See [Continuations](continuations.md).

### `with_retries(*, max_tries=None, base_delay=2.0, max_delay=600.0, on=(Exception,))`

The decorator `@tide.task` applies by default. Use it directly to limit which exception types are retried. See [Retries](retries.md#choosing-what-to-retry).

## FastAPI routers

### `create_monitoring_router(tide, *, prefix="/jobs") -> APIRouter`

Adds `GET {prefix}/health`, `GET {prefix}/stats`, and `GET {prefix}/{job_id}`.

### `create_dashboard_router(tide, *, prefix="/tide", limit=50, refresh_seconds=5) -> APIRouter`

Adds `GET {prefix}` (the dashboard) and `GET {prefix}/job?job_id=` (the job detail page), plus the HTML fragments they poll for live updates: `GET {prefix}/live` and `GET {prefix}/job/live?job_id=`. `refresh_seconds` is the poll interval. All routes are left out of the OpenAPI schema.
