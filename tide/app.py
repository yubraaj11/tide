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

    # worker entrypoint (run: streaq run mymodule:WorkerSettings)
    WorkerSettings = tide.worker_settings()
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from functools import wraps
from typing import Any, Self

from streaq import Worker

from tide.adapters.queue.job_queue import StreaqJobQueue
from tide.adapters.queue.memory_guard import MemoryGuard
from tide.adapters.queue.redis_settings import build_redis_dsn
from tide.adapters.queue.retries import with_retries
from tide.adapters.queue.worker import build_worker, crontab, drop_outdated_crons, whole_seconds
from tide.core.config import Settings
from tide.domain.models.jobs import JobInfo, JobRecord

logger = logging.getLogger(__name__)

Task = Callable[..., Awaitable[Any]]
DEFAULT_QUEUE_NAME = "tide"


class Tide:
    """Facade over the streaQ/Redis job system."""

    def __init__(
        self,
        *,
        redis_dsn: str = "redis://localhost:6379",
        max_jobs: int = 10,
        job_timeout: int = 300,
        max_tries: int = 5,
        keep_result: int = 3600,
        memory_limit_mb: int = 0,
        shutdown_grace: int = 0,
        queue_name: str = DEFAULT_QUEUE_NAME,
    ) -> None:
        self._redis_dsn = redis_dsn
        self._max_jobs = max_jobs
        self._job_timeout = job_timeout
        self._max_tries = max_tries
        self._keep_result = keep_result
        self._memory_limit_mb = memory_limit_mb
        self._shutdown_grace = shutdown_grace
        self._queue_name = queue_name

        # name -> (handler, streaQ options); crons also have a crontab string
        self._functions: dict[str, tuple[Task, dict[str, Any]]] = {}
        self._cron_jobs: dict[str, tuple[Task, str, dict[str, Any]]] = {}
        self._queue: StreaqJobQueue | None = None
        self._connect_lock = asyncio.Lock()

    @classmethod
    def from_env(cls, **overrides: Any) -> "Tide":
        """Build a Tide from environment variables (REDIS_*, WORKER_*).

        Keyword arguments override the env-derived values, e.g.
        `Tide.from_env(queue_name="emails")`. See `.env_example` for the list.
        """
        env = Settings.from_env()
        options: dict[str, Any] = {
            "redis_dsn": build_redis_dsn(env),
            "max_jobs": env.worker_max_jobs,
            "job_timeout": env.worker_job_timeout,
            "max_tries": env.worker_max_tries,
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
            self._functions[task_name] = (handler, self._options(timeout, keep_result, tries))
            f.__tide_name__ = task_name  # type: ignore[attr-defined]
            return f

        return register if fn is None else register(fn)

    def cron(
        self,
        fn: Task | None = None,
        *,
        name: str | None = None,
        timeout: float | None = None,
        keep_result: float = 0,
        max_tries: int = 1,
        **schedule: Any,
    ) -> Task | Callable[[Task], Task]:
        """Register a recurring (cron) task.

        `schedule` takes `month=`, `day=`, `weekday=`, `hour=`, `minute=` and `second=`,
        each an int or a set of ints. It fires once across all workers.
        """
        tab = crontab(**schedule)

        def register(f: Task) -> Task:
            task_name = name or f.__name__
            self._cron_jobs[task_name] = (f, tab, self._options(timeout, keep_result, max_tries))
            f.__tide_name__ = task_name  # type: ignore[attr-defined]
            return f

        return register if fn is None else register(fn)

    def _options(
        self, timeout: float | None, keep_result: float | None, max_tries: int
    ) -> dict[str, Any]:
        return {
            "timeout": timeout if timeout is not None else self._job_timeout,
            "ttl": whole_seconds(keep_result if keep_result is not None else self._keep_result),
            "max_tries": max_tries,
        }

    # ---- producer side ---------------------------------------------------

    async def _get_queue(self) -> StreaqJobQueue:
        async with self._connect_lock:
            if self._queue is None:
                queue = StreaqJobQueue(build_worker(self._redis_dsn, self._queue_name))
                await queue.connect()
                self._queue = queue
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

    def worker_settings(self) -> Worker[None]:
        """Build the streaQ worker for the registered tasks.

        Assign the result at module level and run it with the streaQ CLI:

            WorkerSettings = tide.worker_settings()
            # $ streaq run mymodule:WorkerSettings
        """
        if not self._functions and not self._cron_jobs:
            raise RuntimeError("no tasks registered; use @tide.task before worker_settings()")

        guard = MemoryGuard(self._memory_limit_mb)
        memory_label = f"{self._memory_limit_mb}MB" if guard.enabled else "off"
        n_tasks, n_cron = len(self._functions), len(self._cron_jobs)

        @asynccontextmanager
        async def lifespan() -> AsyncIterator[None]:
            await drop_outdated_crons(worker)
            logger.info(
                "tide worker started: %d tasks, %d cron jobs, memory_guard=%s",
                n_tasks, n_cron, memory_label,
            )
            yield
            logger.info("tide worker stopped")

        worker = build_worker(
            self._redis_dsn,
            self._queue_name,
            concurrency=self._max_jobs,
            # On SIGTERM, let in-flight jobs finish for this long before
            # cancelling (and re-queuing) them. 0 = cancel immediately.
            grace_period=self._shutdown_grace,
            lifespan=lifespan,
        )
        # Never fetch a job before there is a free slot for it: when a worker stops, jobs it
        # fetched but didn't start stay claimed for idle_timeout (60s). Set here because
        # streaQ 8.0 reads prefetch=0 as "use the default".
        worker.prefetch = worker.concurrency
        queue = StreaqJobQueue(worker)  # shares the running worker's connection

        def with_ctx(name: str, handler: Task) -> Task:
            @wraps(handler)
            async def run(*args: Any, **kwargs: Any) -> Any:
                task = worker.registry[name].context
                ctx = {
                    "job_id": task.task_id,
                    "job_try": task.tries,
                    "redis": worker.redis,
                    "queue": queue,
                }
                return await handler(ctx, *args, **kwargs)

            return run

        for name, (handler, options) in self._functions.items():
            worker.task(name=name, **options)(with_ctx(name, handler))
        for name, (handler, tab, options) in self._cron_jobs.items():
            worker.cron(tab, name=name, **options)(with_ctx(name, handler))

        @worker.middleware
        def recycle_on_high_memory(run_task: Task) -> Task:
            async def wrapped(*args: Any, **kwargs: Any) -> Any:
                try:
                    return await run_task(*args, **kwargs)
                finally:
                    guard.check()  # OOM resilience: recycle before the kernel kills us

            return wrapped

        return worker
