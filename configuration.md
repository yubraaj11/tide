---
description: "Configure Tide in code or with environment variables: Redis connection, queue name, concurrency, job timeouts, memory limit and graceful shutdown."
---

# Configuration

There are two ways to configure a `Tide` instance, and you can combine them.

```python
# 1. From environment variables (recommended for services)
tide = Tide.from_env()

# 2. Explicitly
tide = Tide(redis_dsn="redis://:pw@redis:6379/0", max_jobs=20, memory_limit_mb=400)

# Both: env for everything, with explicit overrides
tide = Tide.from_env(queue_name="emails", max_jobs=50)
```

`from_env()` reads the environment when it is called. Values passed as keyword arguments take precedence over environment variables.

## Settings

| Constructor argument | Environment variable | Default | Description |
|---|---|---|---|
| `redis_dsn` | `REDIS_DSN` | – | Full Redis URL (`redis://` or `rediss://` for TLS). Overrides the discrete fields. |
| – | `REDIS_HOST` | `localhost` | Redis host |
| – | `REDIS_PORT` | `6379` | Redis port |
| – | `REDIS_DATABASE` | `0` | Redis database number |
| – | `REDIS_PASSWORD` | – | Redis password |
| `redis_settings` | – | – | An `arq.connections.RedisSettings`, for full control (Sentinel, timeouts, SSL options). Overrides `redis_dsn`. |
| `max_jobs` | `WORKER_MAX_JOBS` | `10` | Maximum concurrent jobs per worker process |
| `job_timeout` | `WORKER_JOB_TIMEOUT` | `300` | Seconds before a job is cancelled and failed (not retried) |
| `max_tries` | `WORKER_MAX_TRIES` | `5` | Default total attempts per job |
| `queue_read_limit` | `WORKER_QUEUE_READ_LIMIT` | `100` | Maximum jobs pulled from Redis in one poll (bounds memory) |
| `keep_result` | `WORKER_KEEP_RESULT` | `3600` | Seconds a job's result and status are kept |
| `memory_limit_mb` | `WORKER_MEMORY_LIMIT_MB` | `0` (off) | Soft RSS limit. The worker recycles itself when it's crossed. See [Deployment](deployment.md#oom-resilience). |
| `shutdown_grace` | `WORKER_SHUTDOWN_GRACE` | `0` | Seconds in-flight jobs may run after SIGTERM before they are cancelled and re-queued |
| `queue_name` | – | `arq:queue` | Redis key of the queue. Producers and workers must match. |

The worker settings (`max_jobs`, `job_timeout`, `queue_read_limit`, `memory_limit_mb`, `shutdown_grace`) take effect in the process that runs `worker_settings()`. Producers ignore them, so the same module can serve both roles.

Per-task overrides (`max_tries`, `timeout`, `keep_result`) go on `@tide.task`. See [Tasks](tasks.md#defining-tasks).

A copy-paste template is in [`.env_example`](https://github.com/yubraaj11/tide/blob/dev/.env_example).

## Choosing values

| Situation | Suggestion |
|---|---|
| Lots of short I/O tasks (HTTP calls, emails) | Raise `max_jobs` to 50–100 |
| CPU-heavy or memory-heavy tasks | `max_jobs` 1–4, and scale out with more pods |
| Long tasks | Raise `job_timeout`, and set `shutdown_grace` ≈ `job_timeout` so deploys don't cut jobs short |
| Status checked long after the job ran | Raise `keep_result`. Redis memory grows with the number of stored results. |
| Running in Kubernetes with a memory limit | Set `memory_limit_mb` to about 80% of the limit |

## Redis

- Use Redis 6.2 or newer.
- Turn on persistence (`appendonly yes`) so queued jobs survive a Redis restart.
- Set `maxmemory-policy noeviction`. An evicting policy can silently drop queued jobs.
- Treat Redis as trusted. arq stores job arguments with `pickle`, so anyone who can write to the queue can run code on your workers. Don't expose Redis publicly. Use a password or ACL, and TLS (`rediss://`) across networks.
