"""The Tide application object: the public code API.

A single `Tide` instance owns the Redis connection, the task registry, the
producer-side methods (enqueue / status / stats / health) and the worker
configuration. Define it once in a module, import it from both your producer
(e.g. a web app) and your worker entrypoint.

    from tide import Tide

    tide = Tide(redis_dsn="redis://localhost")

    @tide.task(max_tries=5)
    async def send_email(ctx, user_id: int):
        ...

    # producer
    await tide.enqueue(send_email, 42, delay=60)

    # worker entrypoint (run: arq mymodule.WorkerSettings)
    WorkerSettings = tide.worker_settings()
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Self

from arq import create_pool
from arq import cron as arq_cron
from arq.connections import RedisSettings
from arq.worker import func

from tide.adapters.queue.job_queue import ArqJobQueue
from tide.adapters.queue.memory_guard import MemoryGuard
from tide.adapters.queue.redis_settings import build_redis_settings
from tide.adapters.queue.retries import with_retries
from tide.core.config import Settings
from tide.domain.models.jobs import JobInfo, JobRecord

logger = logging.getLogger(__name__)

Task = Callable[..., Awaitable[Any]]
DEFAULT_QUEUE_NAME = "arq:queue"


class Tide:
    """Facade over the arq/Redis job system."""

    def __init__(
        self,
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
        queue_name: str = DEFAULT_QUEUE_NAME,
    ) -> None:
        if redis_settings is not None:
            self._redis_settings = redis_settings
        elif redis_dsn:
            self._redis_settings = RedisSettings.from_dsn(redis_dsn)
        else:
            self._redis_settings = RedisSettings()

        self._max_jobs = max_jobs
        self._job_timeout = job_timeout
        self._max_tries = max_tries
        self._queue_read_limit = queue_read_limit
        self._keep_result = keep_result
        self._memory_limit_mb = memory_limit_mb
        self._shutdown_grace = shutdown_grace
        self._queue_name = queue_name

        self._functions: dict[str, Any] = {}
        self._cron_jobs: list[Any] = []
        self._queue: ArqJobQueue | None = None

    @classmethod
    def from_env(cls, **overrides: Any) -> "Tide":
        """Build a Tide from environment variables (REDIS_*, WORKER_*).

        Keyword arguments override the env-derived values, e.g.
        `Tide.from_env(queue_name="emails")`. See `.env_example` for the list.
        """
        env = Settings.from_env()
        options: dict[str, Any] = {
            "redis_settings": build_redis_settings(env),
            "max_jobs": env.worker_max_jobs,
            "job_timeout": env.worker_job_timeout,
            "max_tries": env.worker_max_tries,
            "queue_read_limit": env.worker_queue_read_limit,
            "keep_result": env.worker_keep_result,
            "memory_limit_mb": env.worker_memory_limit_mb,
            "shutdown_grace": env.worker_shutdown_grace,
        }
        options.update(overrides)
        return cls(**options)

    # ---- task registration ----------------------------------------------

    def task(
        self,
        fn: Task | None = None,
        *,
        name: str | None = None,
        max_tries: int | None = None,
        base_delay: float = 2.0,
        max_delay: float = 600.0,
        retries: bool = True,
        timeout: float | None = None,
        keep_result: float | None = None,
    ) -> Task | Callable[[Task], Task]:
        """Register an async function as a background task.

        With `retries=True` (default) failures retry with exponential backoff up
        to `max_tries` (falling back to the instance default). The original
        function is returned so it can be referenced in `enqueue(...)`.
        """

        def register(f: Task) -> Task:
            task_name = name or f.__name__
            tries = max_tries if max_tries is not None else self._max_tries
            handler = (
                with_retries(max_tries=tries, base_delay=base_delay, max_delay=max_delay)(f)
                if retries
                else f
            )
            self._functions[task_name] = func(
                handler, name=task_name, timeout=timeout, keep_result=keep_result, max_tries=tries
            )
            f.__tide_name__ = task_name  # type: ignore[attr-defined]
            return f

        return register if fn is None else register(fn)

    def cron(
        self, fn: Task | None = None, *, name: str | None = None, **schedule: Any
    ) -> Task | Callable[[Task], Task]:
        """Register a recurring (cron) task.

        Accepts arq's cron schedule kwargs (`hour=`, `minute=`, `weekday=`, ...).
        `unique=True` (arq default) ensures it fires once across all workers.
        """

        def register(f: Task) -> Task:
            task_name = name or f.__name__
            self._cron_jobs.append(arq_cron(f, name=task_name, **schedule))
            f.__tide_name__ = task_name  # type: ignore[attr-defined]
            return f

        return register if fn is None else register(fn)

    # ---- producer side ---------------------------------------------------

    async def _get_queue(self) -> ArqJobQueue:
        if self._queue is None:
            pool = await create_pool(self._redis_settings, default_queue_name=self._queue_name)
            self._queue = ArqJobQueue(pool)
        return self._queue

    async def connect(self) -> None:
        """Eagerly open the Redis connection (otherwise opened on first use)."""
        await self._get_queue()

    async def enqueue(
        self,
        task: Task | str,
        *args: Any,
        job_id: str | None = None,
        delay: float | None = None,
        run_at: datetime | None = None,
        **kwargs: Any,
    ) -> str | None:
        """Enqueue a task by reference (a `@tide.task` function) or by name."""
        if isinstance(task, str):
            name = task
        else:
            name = getattr(task, "__tide_name__", None)
            if name is None:
                raise TypeError("task must be a @tide.task function or a task-name string")
        queue = await self._get_queue()
        return await queue.enqueue(name, *args, job_id=job_id, delay=delay, run_at=run_at, **kwargs)

    async def get_status(self, job_id: str) -> JobInfo:
        return await (await self._get_queue()).get_status(job_id)

    async def stats(self) -> dict[str, int]:
        return await (await self._get_queue()).stats()

    async def health(self) -> str | None:
        return await (await self._get_queue()).health()

    async def queued_jobs(self, limit: int = 50) -> list[JobRecord]:
        return await (await self._get_queue()).queued_jobs(limit)

    async def recent_results(self, limit: int = 50) -> list[JobRecord]:
        return await (await self._get_queue()).recent_results(limit)

    async def get_job(self, job_id: str) -> JobRecord | None:
        return await (await self._get_queue()).get_job(job_id)

    async def close(self) -> None:
        if self._queue is not None:
            await self._queue.close()
            self._queue = None

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    # ---- worker side -----------------------------------------------------

    def worker_settings(self) -> type:
        """Build the arq WorkerSettings class for the registered tasks.

        Assign the result at module level and run it with the arq CLI:

            WorkerSettings = tide.worker_settings()
            # $ arq mymodule.WorkerSettings
        """
        functions = list(self._functions.values())
        cron_jobs = list(self._cron_jobs)
        if not functions and not cron_jobs:
            raise RuntimeError("no tasks registered; use @tide.task before worker_settings()")

        guard = MemoryGuard(self._memory_limit_mb)
        memory_label = f"{self._memory_limit_mb}MB" if guard.enabled else "off"
        n_tasks, n_cron = len(functions), len(cron_jobs)

        async def on_startup(ctx: dict[str, Any]) -> None:
            logger.info(
                "tide worker started: %d tasks, %d cron jobs, memory_guard=%s",
                n_tasks, n_cron, memory_label,
            )

        async def on_shutdown(ctx: dict[str, Any]) -> None:
            logger.info("tide worker stopped")

        async def after_job_end(ctx: dict[str, Any]) -> None:
            guard.check()  # OOM resilience: recycle before the kernel kills us

        # arq reads matching attributes from the class __dict__ (plain functions,
        # not staticmethods, so they come back callable).
        return type(
            "WorkerSettings",
            (),
            {
                "redis_settings": self._redis_settings,
                "queue_name": self._queue_name,
                "functions": functions,
                "cron_jobs": cron_jobs,
                "on_startup": on_startup,
                "on_shutdown": on_shutdown,
                "after_job_end": after_job_end,
                "max_jobs": self._max_jobs,
                "job_timeout": self._job_timeout,
                "max_tries": self._max_tries,
                "queue_read_limit": self._queue_read_limit,
                "keep_result": self._keep_result,
                "health_check_interval": 30,
                # On SIGTERM, let in-flight jobs finish for this long before
                # cancelling (and re-queuing) them. 0 = cancel immediately.
                "job_completion_wait": self._shutdown_grace,
            },
        )
