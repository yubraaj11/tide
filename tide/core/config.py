import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime configuration, read from the environment.

    Defaults are safe for local development. In Kubernetes everything is
    driven by env vars (see deploy/ and .env_example).
    """

    # Redis / durable queue. A DSN, if provided, takes precedence.
    redis_dsn: str | None = None
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_database: int = 0
    redis_password: str | None = None

    # Worker tuning.
    worker_max_jobs: int = 10           # max concurrent jobs in one worker process
    worker_job_timeout: int = 300       # seconds before a single job is cancelled
    worker_max_tries: int = 5           # total attempts per job before it is failed
    worker_queue_read_limit: int = 100  # cap jobs pulled from Redis at once (prefetch bound)
    worker_keep_result: int = 3600      # seconds results are retained in Redis

    # OOM resilience: soft RSS limit. When the worker process crosses this it
    # drains gracefully and exits so the pod restarts before the kernel OOM-kills
    # it. Set BELOW the k8s memory limit (leave headroom). 0 disables the guard.
    worker_memory_limit_mb: int = 0

    # Graceful shutdown: on SIGTERM (a deploy, scale-down, or the memory guard),
    # stop fetching and give in-flight jobs this many seconds to finish before
    # they are cancelled and re-queued. 0 cancels them immediately.
    worker_shutdown_grace: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        def _int(name: str, default: int) -> int:
            value = os.getenv(name)
            return int(value) if value not in (None, "") else default

        return cls(
            redis_dsn=os.getenv("REDIS_DSN") or None,
            redis_host=os.getenv("REDIS_HOST", cls.redis_host),
            redis_port=_int("REDIS_PORT", cls.redis_port),
            redis_database=_int("REDIS_DATABASE", cls.redis_database),
            redis_password=os.getenv("REDIS_PASSWORD") or None,
            worker_max_jobs=_int("WORKER_MAX_JOBS", cls.worker_max_jobs),
            worker_job_timeout=_int("WORKER_JOB_TIMEOUT", cls.worker_job_timeout),
            worker_max_tries=_int("WORKER_MAX_TRIES", cls.worker_max_tries),
            worker_queue_read_limit=_int("WORKER_QUEUE_READ_LIMIT", cls.worker_queue_read_limit),
            worker_keep_result=_int("WORKER_KEEP_RESULT", cls.worker_keep_result),
            worker_memory_limit_mb=_int("WORKER_MEMORY_LIMIT_MB", cls.worker_memory_limit_mb),
            worker_shutdown_grace=_int("WORKER_SHUTDOWN_GRACE", cls.worker_shutdown_grace),
        )
