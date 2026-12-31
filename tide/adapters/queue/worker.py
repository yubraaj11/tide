import logging
import math
import pickle
from collections.abc import Collection
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_OID, uuid5

from streaq import Worker

logger = logging.getLogger(__name__)

CronField = int | Collection[int] | None


def build_worker(redis_dsn: str, queue_name: str, **options: Any) -> Worker[None]:
    """Create the streaQ object that both producers and worker processes use.

    Both sides must agree on the queue name and the serializer, so build it here only.
    """
    return Worker(
        redis_url=redis_dsn,
        queue_name=queue_name,
        serializer=_dumps,
        tz=datetime.now().astimezone().tzinfo,  # cron fields are in the worker's local time
        **options,
    )


def _dumps(data: Any) -> bytes:
    """Pickle job data, storing a failure in place of a result that can't be pickled.

    streaQ serializes results outside the task, so an error there would take down
    the whole worker, along with every other job running on it.
    """
    try:
        return pickle.dumps(data)
    except Exception as exc:
        if not (isinstance(data, dict) and "r" in data):  # job arguments: enqueue() raises
            raise
        logger.exception("result of %s can't be pickled; storing it as failed", data["f"])
        error = RuntimeError(f"unable to serialize result {data['r']!r}: {exc!r}")
        return pickle.dumps({**data, "s": False, "r": error})


async def drop_outdated_crons(worker: Worker[Any]) -> None:
    """Forget cron schedules in Redis that this worker's code no longer defines.

    streaQ keeps schedules in Redis and never removes them, so a deleted or renamed cron
    would fail on every tick, and a rescheduled one would still run once at its old time.
    This assumes that all workers on a queue run the same code.
    """
    current = {name: task.crontab for name, task in worker.registry.items()}
    stored = await worker.redis.hgetall(worker._cron_registry_key)
    for name, tab in stored.items():
        if current.get(name) == tab:
            continue
        next_run = await worker.redis.zscore(worker._cron_schedule_key, name)
        async with worker.redis.pipeline(transaction=True) as pipe:
            pipe.hdel(worker._cron_registry_key, [name])
            pipe.zrem(worker._cron_schedule_key, [name])
            pipe.delete([worker._cron_data_key + name])
            if next_run is not None:  # the next run is already queued, under a derived id
                job_id = uuid5(NAMESPACE_OID, f"{name}{int(next_run)}").hex
                pipe.zrem(worker._queue_key + worker.priorities[-1], [job_id])
                pipe.delete([worker._task_key + job_id])
        logger.info("dropped outdated cron schedule %s (%s)", name, tab)


def whole_seconds(seconds: float) -> int:
    """Round a result lifetime up: Redis expiries set by streaQ are whole seconds."""
    return math.ceil(seconds)


def crontab(
    *,
    month: CronField = None,
    day: CronField = None,
    weekday: CronField | str = None,
    hour: CronField = None,
    minute: CronField = None,
    second: CronField = 0,
) -> str:
    """Translate cron keyword arguments into the crontab string streaQ expects.

    Unset fields match any value. `weekday` counts from Monday = 0 (or "mon".."sun"),
    while crontab counts from Sunday = 0.
    """
    if isinstance(weekday, int):
        weekday = (weekday + 1) % 7
    elif weekday is not None and not isinstance(weekday, str):
        weekday = {(d + 1) % 7 for d in weekday}
    # second minute hour day month weekday year
    return " ".join(_field(f) for f in (second, minute, hour, day, month, weekday, None))


def _field(value: CronField | str) -> str:
    if value is None:
        return "*"
    if isinstance(value, int | str):
        return str(value)
    return ",".join(str(v) for v in sorted(value))
