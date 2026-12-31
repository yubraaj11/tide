---
description: "Monitor tide-jobs job queues with Python APIs, FastAPI JSON endpoints and a live-updating HTML dashboard showing queued, running and finished jobs."
---

# Monitoring and dashboard

tide-jobs has three monitoring surfaces. The two HTTP ones need the `api` extra (`uv add "tide-jobs[api]"`).

| Surface | Use it for |
|---|---|
| Python methods on `Tide` | Your own endpoints, metrics exporters, and scripts |
| JSON router (`create_monitoring_router`) | Health checks, alerts, and other services |
| HTML dashboard (`create_dashboard_router`) | People looking at the queue |

## Python API

```python
await tide.stats()                  # {"queued": 4, "deferred": 1, "in_progress": 2}
await tide.health()                 # worker heartbeat line, or None
await tide.get_status(job_id)       # JobInfo
await tide.get_job(job_id)          # JobRecord (function, tries, times, result), or None
await tide.queued_jobs(limit=50)    # list[JobRecord], soonest first
await tide.recent_results(limit=50) # list[JobRecord], newest first
```

- `queued`: jobs that are due and waiting for a free worker slot
- `deferred`: jobs scheduled for later, including retries waiting out their backoff and the next run of each cron job
- `in_progress`: jobs currently running on a worker
- `health()`: the line a worker writes to Redis about once a minute, for example `worker d18c3a90 {completed: 10, retried: 2, running: 1}`. It returns `None` if no worker on this queue has reported in the last 60 seconds, so it can stay set for up to a minute after the last worker stops.

`recent_results` returns up to `limit` stored results (they are kept for `keep_result` seconds). If tasks use different `keep_result` values, longer-kept results are preferred when there are more than `limit`. It's meant for a dashboard view, not an audit log.

## JSON endpoints

```python
from fastapi import FastAPI
from tide.adapters.api.monitoring import create_monitoring_router

app = FastAPI()
app.include_router(create_monitoring_router(tide))          # prefix="/jobs" by default
```

| Endpoint | Response |
|---|---|
| `GET /jobs/health` | `200 {"health": "<line>"}`, or `503` if no worker has reported |
| `GET /jobs/stats` | `200 {"queued": n, "deferred": n, "in_progress": n}` |
| `GET /jobs/{job_id}` | `200 {"job_id", "state", "result", "error"}`, or `404` |

Job ids `health` and `stats` can't be looked up through this router because those paths are taken. Avoid them as custom ids.

`/jobs/health` is a useful **readiness signal for the system as a whole**: it reports whether any worker is consuming the queue. Don't use it as the producer's own liveness probe. An API pod shouldn't restart because the workers are down.

## Dashboard

```python
from tide.adapters.api.dashboard import create_dashboard_router

app.include_router(create_dashboard_router(tide))           # -> GET /tide
```

The dashboard is plain server-rendered HTML with a few lines of inline JavaScript and no extra dependencies. It shows:

- counters for queued, in progress, and deferred jobs, plus whether a worker is online
- the waiting jobs, with function, enqueue time, scheduled time, and attempt
- recent results, with outcome, finish time, attempts, and a truncated result or error
- a detail view for each job at `/tide/job?job_id=...`: state, function, attempt, enqueue/scheduled/finish times, and the full result or error. Every job id in the tables links to it, and the header has a lookup box.

**Live updates.** Every `refresh_seconds` (default 5), each page fetches just its changing part (`/tide/live`, or `/tide/job/live?job_id=...` for a job) and swaps it in place, so the scroll position stays put. Counters and rows that changed since the previous poll flash yellow, so you can watch a job move from *waiting* to *recent results*, or a counter tick up. The header shows when the page last updated, with a **Pause** button. Polling skips hidden tabs, and if the API is unreachable the header says so and keeps retrying. Without JavaScript, the page falls back to a full reload every `refresh_seconds`.

Options: `create_dashboard_router(tide, prefix="/tide", limit=50, refresh_seconds=5)`.

The dashboard is **read-only**. It has no retry, delete, or requeue buttons.

### Securing it

Results and errors can contain sensitive data, and neither router has built-in authentication. Add your own with a FastAPI dependency:

```python
from fastapi import Depends, HTTPException, Request

async def require_admin(request: Request) -> None:
    if request.headers.get("x-admin-token") != settings.admin_token:
        raise HTTPException(status_code=403)

app.include_router(create_dashboard_router(tide), dependencies=[Depends(require_admin)])
app.include_router(create_monitoring_router(tide), dependencies=[Depends(require_admin)])
```

Or expose these routes only on an internal port or ingress.

## Logs

The `streaq` CLI configures logging for the worker. Each job logs a start line (`□`), and an end line: `■` for success, `↻` for a retry, `×` for a failure. tide-jobs adds warnings for retries and memory-guard recycles, and an error when a job fails permanently.

In your own FastAPI or uvicorn producer, you can use the bundled coloured console config:

```python
from tide.core.logging_config import setup_logging
setup_logging()
```
