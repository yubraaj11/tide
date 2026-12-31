---
description: "Install tide-jobs with uv or pip, define an async task, run a worker and enqueue your first background job with Redis in a few minutes."
---

# Getting started

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- Python 3.11 or newer (`uv python install 3.12` if you don't have one)
- A Redis server, version 7.0 or newer

## Install

In a new project:

```bash
uv init myapp && cd myapp
uv add "tide-jobs[api]"          # library + FastAPI monitoring/dashboard
```

In an existing uv project, run only `uv add "tide-jobs[api]"`. Use `uv add tide-jobs` if you don't need FastAPI.

The distribution is called `tide-jobs`, but the import name is `tide`. It's a standard PyPI package, so `pip install tide-jobs` works too.

## Option A: run the bundled example with Docker

The repository ships a complete example: a FastAPI producer, a worker, and Redis.

```bash
git clone https://github.com/yubraaj11/tide-jobs && cd tide-jobs
docker compose up --build
```

If port 8000 is taken, set another host port: `TIDE_API_PORT=8080 docker compose up --build`.

```bash
curl -X POST "localhost:8000/jobs/example?user_id=5"   # -> {"job_id": "..."}
curl "localhost:8000/jobs/<job_id>"                     # -> {"state": "succeeded", ...}
open http://localhost:8000/tide                         # dashboard
```

## Option B: your own first task

### 1. Start Redis

```bash
docker run -d --name redis -p 6379:6379 redis:7-alpine
```

### 2. Define a tide-jobs instance and a task

Put these in one module that both the producer and the worker can import:

```python
# myapp/jobs.py
import logging
from tide import Tide

logger = logging.getLogger(__name__)

tide = Tide.from_env()  # defaults to localhost:6379

@tide.task(max_tries=3)
async def resize_image(ctx, image_id: int) -> str:
    logger.info("resizing %s (attempt %s)", image_id, ctx["job_try"])
    ...
    return f"resized:{image_id}"

# The worker entrypoint. The streaQ CLI imports this attribute.
WorkerSettings = tide.worker_settings()
```

A task is an `async def` whose first argument is `ctx`, a dict that tide-jobs passes in. It holds `job_id`, `job_try` (starting at 1), and `redis` (the worker's [coredis](https://coredis.readthedocs.io/) client, which returns strings rather than bytes). Any further arguments are your own.

!!! note "`worker_settings()` comes last"
    `worker_settings()` captures the tasks registered so far. Call it at the bottom of the module, after every `@tide.task` and `@tide.cron`.

### 3. Start a worker

```bash
uv run streaq run myapp.jobs:WorkerSettings
```

### 4. Enqueue from anywhere

```python
# producer.py
import asyncio
from myapp.jobs import tide, resize_image

async def main():
    async with tide:                                   # opens/closes the Redis pool
        job_id = await tide.enqueue(resize_image, 7)
        await asyncio.sleep(1)
        print(await tide.get_status(job_id))
        # JobInfo(job_id='...', state=<JobState.SUCCEEDED>, result="'resized:7'", error=None)

asyncio.run(main())
```

```bash
uv run python producer.py
```

### 5. Watch it

Mount the dashboard in any FastAPI app (see [Monitoring](monitoring.md)), or call `await tide.stats()` and `await tide.recent_results()` from Python.

## What next

- [Tasks and enqueuing](tasks.md): delays, schedules, idempotent ids, and per-task options.
- [Configuration](configuration.md): every setting and its environment variable.
