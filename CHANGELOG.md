# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [0.1.0] - Unreleased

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
