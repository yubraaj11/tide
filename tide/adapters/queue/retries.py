import logging
import random
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, TypeVar

from arq import ArqRedis
from arq.worker import Retry

logger = logging.getLogger(__name__)

T = TypeVar("T")
Task = Callable[..., Awaitable[T]]

DEFAULT_MAX_TRIES = 5


def with_retries(
    *,
    max_tries: int | None = None,
    base_delay: float = 2.0,
    max_delay: float = 600.0,
    on: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Task[T]], Task[T]]:
    """Give a task Hangfire-style automatic retries with exponential backoff.

    arq only retries on an explicit `Retry` exception (a plain exception is a
    terminal failure). This decorator converts failures into `Retry(defer=...)`
    with exponential backoff + jitter, until `max_tries` is reached, after which
    the original exception propagates and arq records the job as failed.

    `max_tries` must not exceed the worker's `max_tries`, otherwise arq fails the
    job before this decorator's final attempt. `Tide.task` keeps them aligned.
    """
    limit = max_tries if max_tries is not None else DEFAULT_MAX_TRIES

    def decorator(task: Task[T]) -> Task[T]:
        @wraps(task)
        async def wrapper(ctx: dict[str, Any], *args: Any, **kwargs: Any) -> T:
            try:
                return await task(ctx, *args, **kwargs)
            except Retry:
                raise  # an explicit Retry from the task: honour it as-is
            except on as exc:
                job_try: int = ctx.get("job_try", 1)
                if job_try >= limit:
                    logger.error(
                        "job %s failed permanently after %d attempts: %r",
                        ctx.get("job_id"), job_try, exc,
                    )
                    raise
                delay = min(max_delay, base_delay * 2 ** (job_try - 1))
                delay *= 0.5 + random.random() / 2  # full jitter on the upper half
                logger.warning(
                    "job %s attempt %d/%d failed (%r); retrying in %.1fs",
                    ctx.get("job_id"), job_try, limit, exc, delay,
                )
                raise Retry(defer=delay) from exc

        return wrapper

    return decorator


async def continue_with(
    ctx: dict[str, Any], function: str, *args: Any, **kwargs: Any
) -> str | None:
    """Enqueue a follow-up job (a Hangfire continuation).

    Call at the end of a task body: the continuation is enqueued only if the
    task reaches this point, i.e. only on success. If the task fails (or
    retries), the continuation is never scheduled.
    """
    pool: ArqRedis = ctx["redis"]
    job = await pool.enqueue_job(function, *args, **kwargs)
    return job.job_id if job is not None else None
