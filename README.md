<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/yubraaj11/tide-jobs/main/assets/logo-dark.svg">
    <img src="https://raw.githubusercontent.com/yubraaj11/tide-jobs/main/assets/logo-light.svg" alt="tide-jobs: durable background jobs for Python" width="264">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/yubraaj11/tide-jobs/actions/workflows/ci.yml"><img src="https://github.com/yubraaj11/tide-jobs/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/streaQ-Redis%20jobs-DC382D?logo=redis&logoColor=white" alt="streaQ + Redis">
  <img src="https://img.shields.io/badge/Kubernetes-OOM%20resilient-326CE5?logo=kubernetes&logoColor=white" alt="Kubernetes">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT">
</p>

**Durable background jobs for Python microservices, in the style of Hangfire.** tide-jobs is built on [streaQ](https://streaq.readthedocs.io/) and Redis.

Jobs are written to Redis before they run, so worker crashes, deploys, and pod restarts don't lose them. Failed jobs retry with exponential backoff. A worker approaching its memory limit recycles itself gracefully instead of being OOM-killed mid-job. A small dashboard shows what's going on.

```python
from tide import Tide

tide = Tide.from_env()                       # REDIS_* / WORKER_* env vars

@tide.task(max_tries=5)
async def send_email(ctx, user_id: int) -> str:
    ...
    return f"sent:{user_id}"

await tide.enqueue(send_email, 42, delay=60)   # from your API / any producer
WorkerSettings = tide.worker_settings()        # run with: uv run streaq run myapp.jobs:WorkerSettings
```

## Features

- **Fire-and-forget jobs** with automatic retries: exponential backoff with jitter, then the job is marked failed
- **Delayed and scheduled jobs**: `delay=` or `run_at=`
- **Recurring cron jobs** that fire once across all workers
- **Continuations**: run B only after A succeeds
- **Idempotent enqueue**: reusing a `job_id` is a no-op
- **Monitoring**: JSON endpoints, plus a read-only HTML dashboard for FastAPI
- **OOM resilience and graceful shutdown**: a memory guard, bounded intake, and in-flight jobs that finish on SIGTERM

## Install

With [uv](https://docs.astral.sh/uv/):

```bash
uv add "tide-jobs[api]"    # + FastAPI monitoring router and dashboard
uv add tide-jobs           # core only (producer + worker)
```

The import name is `tide`. tide-jobs needs Python 3.11+ and Redis 7.0+. It is a standard PyPI package, so `pip install tide-jobs` also works.

## Try the bundled example

With Docker, in one command:

```bash
git clone https://github.com/yubraaj11/tide-jobs && cd tide-jobs
docker compose up --build       # Redis + example API + worker
```

Or locally with uv, against a Redis running on `localhost:6379`:

```bash
uv sync --extra api
uv run streaq run tide.example.app:WorkerSettings          # terminal 1: worker
uv run uvicorn tide.example.api:app --port 8000     # terminal 2: API + dashboard
```

Then:

```bash
curl -X POST "localhost:8000/jobs/example?user_id=5"   # -> {"job_id": "..."}
curl "localhost:8000/jobs/<job_id>"                     # -> {"state": "succeeded", ...}
open http://localhost:8000/tide                         # dashboard
```

If port 8000 is taken, use `TIDE_API_PORT=8080 docker compose up --build`.

## Documentation

Full docs: **<https://yubraaj11.github.io/tide-jobs/>**. The source is in [`docs/`](https://github.com/yubraaj11/tide-jobs/tree/main/docs).

- [Getting started](https://yubraaj11.github.io/tide-jobs/getting-started/)
- [Tasks and enqueuing](https://yubraaj11.github.io/tide-jobs/tasks/) · [Retries](https://yubraaj11.github.io/tide-jobs/retries/) · [Continuations](https://yubraaj11.github.io/tide-jobs/continuations/) · [Cron](https://yubraaj11.github.io/tide-jobs/cron/)
- [Monitoring and dashboard](https://yubraaj11.github.io/tide-jobs/monitoring/)
- [Integrating with your service](https://yubraaj11.github.io/tide-jobs/integrating/)
- [Configuration](https://yubraaj11.github.io/tide-jobs/configuration/) · [Deployment and OOM resilience](https://yubraaj11.github.io/tide-jobs/deployment/)
- [Upgrading from 0.2 to 0.3](https://yubraaj11.github.io/tide-jobs/upgrading/) · [Migrating from arq](https://yubraaj11.github.io/tide-jobs/migrate-from-arq/)
- [API reference](https://yubraaj11.github.io/tide-jobs/api-reference/) · [Architecture](https://yubraaj11.github.io/tide-jobs/architecture/) · [FAQ](https://yubraaj11.github.io/tide-jobs/faq/)

## Development

```bash
uv sync --all-groups --extra api
uv run ruff check .
uv run pytest                    # integration tests need Redis; see CONTRIBUTING.md
uv run --group docs mkdocs serve
```

See [CONTRIBUTING.md](https://github.com/yubraaj11/tide-jobs/blob/main/CONTRIBUTING.md).

## License

[MIT](https://github.com/yubraaj11/tide-jobs/blob/main/LICENSE)
