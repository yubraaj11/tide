# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- New Tide logo and icons in the README, the documentation site (with a banner on its home page), and the dashboard (header and favicon).

### Changed
- The documentation site uses the Shadcn theme instead of Material.

### Fixed
- `stats()` and `queued_jobs()` could count a job enqueued in the same millisecond as deferred instead of queued, because they truncated the current time while arq rounds it. They now use arq's own clock.

## [0.2.0] - 2026-12-13

### Added
- `Tide.get_job(job_id)`: the full `JobRecord` of one job (waiting, running or finished).
- Dashboard live updates: pages refresh their data in place every `refresh_seconds`, highlight changed counters and rows, and have a pause button. Without JavaScript they fall back to a full reload.
- Dashboard job detail view now shows function, attempt, enqueue/scheduled/finish times, and the full result or error, and updates live.

### Changed
- `Tide.__aenter__` is annotated as returning `Self`, so `async with` keeps the subclass type.
- Lock file refreshed: fastapi 0.166, uvicorn 0.56, colorlog 6.12. The minimum versions are unchanged.

## [0.1.0] - 2026-12-13

First public release.

### Added
- `Tide` facade: task and cron registration, `enqueue` (by reference or by name, with `delay`, `run_at`, and an idempotent `job_id`), `get_status`, `stats`, `health`, and `worker_settings()`.
- Automatic retries with exponential backoff and jitter (`with_retries`, applied by `@tide.task`).
- Continuations (`continue_with`).
- `Tide.from_env()`: configuration from `REDIS_*` / `WORKER_*` environment variables.
- `shutdown_grace` / `WORKER_SHUTDOWN_GRACE`: in-flight jobs can finish on SIGTERM before being cancelled.
- Memory guard (`memory_limit_mb`) for graceful recycling before an OOM kill.
- `queued_jobs()` and `recent_results()` listings.
- FastAPI integration: a JSON monitoring router and a read-only HTML dashboard.
- Docker image, `docker-compose.yml`, and Kubernetes manifests (API, worker, and a dev Redis).
- Test suite (unit tests, plus Redis-backed integration tests), CI, and an MkDocs documentation site.

### Fixed
- `stats()["queued"]` no longer counts jobs that are already running. They are reported as `in_progress`.
