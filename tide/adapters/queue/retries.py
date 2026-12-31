import logging
import random
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, TypeVar

from streaq import StreaqRetry

logger = logging.getLogger(__name__)

T = TypeVar("T")
Task = Callable[..., Awaitable[T]]

DEFAULT_MAX_TRIES = 5


class Retry(StreaqRetry):
    """Raise from a task to run it again after `defer` seconds."""

    def __init__(self, defer: float) -> None:
        super().__init__(delay=defer)


def with_retries(
    *,
    max_tries: int | None = None,
    base_delay: float = 2.0,
    max_delay: float = 600.0,
    on: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Task[T]], Task[T]]:
    """Give a task Hangfire-style automatic retries with exponential backoff.

    streaQ only retries on an explicit `Retry` exception (a plain exception is a
    terminal failure). This decorator converts failures into `Retry(defer=...)`
    with exponential backoff + jitter, until `max_tries` is reached, after which
    the original exception propagates and streaQ records the job as failed.

    `max_tries` must not exceed the worker's `max_tries`, otherwise streaQ fails the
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
    ctx: dict[str, Any], function: str, *args: Any, _job_id: str | None = None, **kwargs: Any
) -> str | None:
    """Enqueue a follow-up job (a Hangfire continuation).

    Call at the end of a task body: the continuation is enqueued only if the
    task reaches this point, i.e. only on success. If the task fails (or
    retries), the continuation is never scheduled. `_job_id` sets an explicit id,
    which makes the follow-up safe to enqueue twice.
    """
    return await ctx["queue"].enqueue(function, *args, job_id=_job_id, **kwargs)
