import time
from datetime import datetime
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis
from arq.jobs import Job, JobStatus

from tide.adapters.queue.redis_settings import build_redis_settings
from tide.core.config import Settings
from tide.domain.models.jobs import JobInfo, JobState
from tide.ports.output.job_queue import JobQueuePort

_STATE_MAP = {
    JobStatus.deferred: JobState.DEFERRED,
    JobStatus.queued: JobState.QUEUED,
    JobStatus.in_progress: JobState.IN_PROGRESS,
    JobStatus.not_found: JobState.NOT_FOUND,
}


class ArqJobQueue(JobQueuePort):
    """arq/Redis-backed implementation of the job queue port."""

    def __init__(self, pool: ArqRedis) -> None:
        self._pool = pool

    @classmethod
    async def create(cls, settings: Settings) -> "ArqJobQueue":
        pool = await create_pool(build_redis_settings(settings))
        return cls(pool)

    @property
    def _queue_name(self) -> str:
        return self._pool.default_queue_name

    async def enqueue(
        self,
        function: str,
        *args: Any,
        job_id: str | None = None,
        delay: float | None = None,
        run_at: datetime | None = None,
        **kwargs: Any,
    ) -> str | None:
        job = await self._pool.enqueue_job(
            function,
            *args,
            _job_id=job_id,
            _defer_by=delay,
            _defer_until=run_at,
            **kwargs,
        )
        return job.job_id if job is not None else None

    async def get_status(self, job_id: str) -> JobInfo:
        job = Job(job_id, self._pool, _queue_name=self._queue_name)
        status = await job.status()
        if status is JobStatus.complete:
            result_info = await job.result_info()
            if result_info is not None and result_info.success:
                return JobInfo(job_id, JobState.SUCCEEDED, result=repr(result_info.result))
            error = repr(result_info.result) if result_info is not None else None
            return JobInfo(job_id, JobState.FAILED, error=error)
        return JobInfo(job_id, _STATE_MAP[status])

    async def stats(self) -> dict[str, int]:
        now_ms = int(time.time() * 1000)
        queued = await self._pool.zcount(self._queue_name, "-inf", now_ms)
        deferred = await self._pool.zcount(self._queue_name, f"({now_ms}", "+inf")
        return {"queued": queued, "deferred": deferred}

    async def health(self) -> str | None:
        raw = await self._pool.get(self._queue_name + ":health-check")
        return raw.decode() if isinstance(raw, bytes) else raw

    async def close(self) -> None:
        await self._pool.aclose()
