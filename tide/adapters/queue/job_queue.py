import asyncio
from datetime import UTC, datetime
from typing import Any

from coredis.exceptions import ResponseError
from streaq import TaskStatus, Worker
from streaq.task import TaskInfo, TaskResult
from streaq.types import Streaq

from tide.domain.models.jobs import JobInfo, JobRecord, JobState
from tide.ports.output.job_queue import JobQueuePort


class StreaqJobQueue(JobQueuePort):
    """streaQ/Redis-backed implementation of the job queue port.

    streaQ has no public API for some of what we read (counters, one stored result),
    so this uses a few of its private key names. The dependency is pinned to one
    major version for that reason.
    """

    def __init__(self, worker: Worker[Any]) -> None:
        self._worker = worker
        self._stop = asyncio.Event()
        self._owner: asyncio.Task[None] | None = None

    async def connect(self) -> None:
        """Open the Redis connection. Not needed for a worker that is already running."""
        ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._owner = asyncio.create_task(self._hold_open(ready))
        try:
            await asyncio.shield(ready)
        except BaseException:
            self._stop.set()
            raise

    async def _hold_open(self, ready: asyncio.Future[None]) -> None:
        # The connection pool must be closed by the task that opened it, but callers
        # may connect in one task (a request) and close in another (app shutdown).
        try:
            async with self._worker:
                ready.set_result(None)
                await self._stop.wait()
        except Exception as exc:
            if ready.done():
                raise
            ready.set_exception(exc)

    async def close(self) -> None:
        self._stop.set()
        if self._owner is not None:
            await self._owner

    async def enqueue(
        self,
        function: str,
        *args: Any,
        job_id: str | None = None,
        delay: float | None = None,
        run_at: datetime | None = None,
        **kwargs: Any,
    ) -> str | None:
        worker = self._worker
        task = worker.enqueue_unsafe(function, *args, **kwargs).start(
            delay=delay, schedule=run_at, id=job_id
        )
        # streaQ drops duplicates atomically but doesn't say so, hence this check. If two
        # producers race on one id, the job still runs once but both may get the id back.
        if job_id is not None and await worker.redis.exists(
            [worker._task_key + job_id, worker._results_key + job_id]
        ):
            return None
        try:
            await task
        except ResponseError as exc:
            if "Function not found" not in str(exc):
                raise
            # Redis lost its data (restart without persistence, failover to an empty node),
            # and with it the function library that streaQ loads only when connecting.
            await worker.redis.function_load(Streaq.CODE, replace=True)
            await task
        return task.id

    async def get_status(self, job_id: str) -> JobInfo:
        record = await self.get_job(job_id)
        if record is None:
            return JobInfo(job_id, JobState.NOT_FOUND)
        return JobInfo(job_id, record.state, result=record.result, error=record.error)

    async def stats(self) -> dict[str, int]:
        worker = self._worker
        delayed_key = worker._queue_key + worker.priorities[-1]
        async with worker.redis.pipeline(transaction=True) as pipe:
            # the stream holds a job until it finishes, so it includes running ones
            in_stream = pipe.xlen(worker._stream_key + worker.priorities[-1])
            running = pipe.scard(worker._running_set)
            delayed = pipe.zcard(delayed_key)
            due = pipe.zcount(delayed_key, "-inf", _now_ms())
        in_progress = await running
        return {
            "queued": max(0, await in_stream - in_progress) + await due,
            "deferred": await delayed - await due,
            "in_progress": in_progress,
        }

    async def queued_jobs(self, limit: int = 50) -> list[JobRecord]:
        worker = self._worker
        running = await worker.redis.smembers(worker._running_set)
        entries = await worker.redis.xrange(
            worker._stream_key + worker.priorities[-1], count=limit + len(running)
        )
        job_ids = [str(e.field_values["task_id"]) for e in entries]
        waiting = [job_id for job_id in job_ids if job_id not in running][:limit]
        infos = await worker._get_info_for_ids(TaskStatus.QUEUED, waiting)
        infos += await worker.get_tasks_by_status(TaskStatus.SCHEDULED, limit=limit)
        return [_waiting_record(info) for info in infos[:limit]]

    async def recent_results(self, limit: int = 50) -> list[JobRecord]:
        results = await self._worker.get_tasks_by_status(TaskStatus.DONE, limit=limit)
        # the index is ordered by expiry, which differs from finish order when
        # tasks have different keep_result values
        return [_result_record(r) for r in sorted(results, key=lambda r: r.finish_time, reverse=True)]

    async def get_job(self, job_id: str) -> JobRecord | None:
        info = await self._worker.info_by_id(job_id)
        if info is not None:
            return _waiting_record(info)
        results = await self._worker._get_results_for_ids([job_id])
        return _result_record(results[0]) if results else None

    async def health(self) -> str | None:
        redis = self._worker.redis
        async for key in redis.scan_iter(match=f"{self._worker._prefix}:health:*", count=500):
            if line := await redis.get(key):
                return str(line)
        return None


def _now_ms() -> int:
    return round(datetime.now(UTC).timestamp() * 1000)


def _from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def _waiting_record(info: TaskInfo) -> JobRecord:
    if info.status is TaskStatus.RUNNING:
        state = JobState.IN_PROGRESS
    elif info.scheduled is not None and info.scheduled > datetime.now(UTC):
        state = JobState.DEFERRED
    else:
        state = JobState.QUEUED
    created = _from_ms(info.created_time)
    return JobRecord(
        job_id=info.task_id,
        function=info.fn_name,
        state=state,
        job_try=info.tries or None,
        enqueue_time=created,
        scheduled_at=info.scheduled or created,
    )


def _result_record(r: TaskResult[Any]) -> JobRecord:
    return JobRecord(
        job_id=r.task_id,
        function=r.fn_name,
        state=JobState.SUCCEEDED if r.success else JobState.FAILED,
        job_try=r.tries,
        enqueue_time=_from_ms(r.created_time),
        finish_time=_from_ms(r.finish_time),
        result=repr(r.result) if r.success else None,
        error=None if r.success else repr(r.exception),
    )
