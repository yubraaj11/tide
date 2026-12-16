import asyncio
from datetime import UTC, datetime
from typing import Any

from arq.connections import ArqRedis
from arq.constants import in_progress_key_prefix, result_key_prefix
from arq.jobs import Job, JobResult, JobStatus
from arq.utils import timestamp_ms

from tide.domain.models.jobs import JobInfo, JobRecord, JobState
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
        now_ms = timestamp_ms()  # arq's clock (rounded ms), so we agree with job scores
        due = await self._pool.zcount(self._queue_name, "-inf", now_ms)
        deferred = await self._pool.zcount(self._queue_name, f"({now_ms}", "+inf")
        # arq keeps a running job in the queue zset until it finishes, so jobs
        # that are "due" include in-progress ones; split them out.
        in_progress = await self._count_in_progress()
        return {"queued": max(0, due - in_progress), "deferred": deferred, "in_progress": in_progress}

    async def _count_in_progress(self) -> int:
        # In-progress markers are global (not per queue): keep only this queue's.
        job_ids = [
            key[len(in_progress_key_prefix) :]
            async for key in self._pool.scan_iter(match=in_progress_key_prefix + "*", count=500)
        ]
        if not job_ids:
            return 0
        scores = await self._pool.zmscore(self._queue_name, job_ids)
        return sum(score is not None for score in scores)

    async def queued_jobs(self, limit: int = 50) -> list[JobRecord]:
        now_ms = timestamp_ms()  # arq's clock (rounded ms), so we agree with job scores
        entries = await self._pool.zrange(self._queue_name, 0, limit - 1, withscores=True)
        jobs = [Job(_decode(job_id), self._pool, _queue_name=self._queue_name) for job_id, _ in entries]
        infos = await asyncio.gather(*(job.info() for job in jobs))
        records = []
        for job, (_, score), info in zip(jobs, entries, infos):
            if info is None:  # finished or expired between the two reads
                continue
            records.append(
                JobRecord(
                    job_id=job.job_id,
                    function=info.function,
                    state=JobState.QUEUED if score <= now_ms else JobState.DEFERRED,
                    job_try=info.job_try,
                    enqueue_time=info.enqueue_time,
                    scheduled_at=datetime.fromtimestamp(score / 1000, tz=UTC),
                )
            )
        return records

    async def recent_results(self, limit: int = 50, scan_cap: int = 1000) -> list[JobRecord]:
        # Results live under global keys with no time index, so read at most
        # `scan_cap` of them (bounded cost) and return the newest `limit`.
        job_ids: list[str] = []
        async for key in self._pool.scan_iter(match=result_key_prefix + "*", count=500):
            job_ids.append(_decode(key)[len(result_key_prefix) :])
            if len(job_ids) >= scan_cap:
                break
        results: list[JobResult | None] = await asyncio.gather(
            *(Job(job_id, self._pool, _queue_name=self._queue_name).result_info() for job_id in job_ids)
        )
        mine = [r for r in results if r is not None and r.queue_name == self._queue_name]
        mine.sort(key=lambda r: r.finish_time, reverse=True)
        return [_result_record(r) for r in mine[:limit]]

    async def get_job(self, job_id: str) -> JobRecord | None:
        job = Job(job_id, self._pool, _queue_name=self._queue_name)
        status = await job.status()
        if status is JobStatus.complete:
            result = await job.result_info()
            return _result_record(result) if result is not None else None
        info = await job.info()
        if info is None:
            return None
        return JobRecord(
            job_id=job_id,
            function=info.function,
            state=_STATE_MAP[status],
            job_try=info.job_try,
            enqueue_time=info.enqueue_time,
            scheduled_at=datetime.fromtimestamp(info.score / 1000, tz=UTC) if info.score else None,
        )

    async def health(self) -> str | None:
        raw = await self._pool.get(self._queue_name + ":health-check")
        return raw.decode() if isinstance(raw, bytes) else raw

    async def close(self) -> None:
        await self._pool.aclose()


def _decode(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value


def _result_record(r: JobResult) -> JobRecord:
    return JobRecord(
        job_id=r.job_id or "",
        function=r.function,
        state=JobState.SUCCEEDED if r.success else JobState.FAILED,
        job_try=r.job_try,
        enqueue_time=r.enqueue_time,
        finish_time=r.finish_time,
        result=repr(r.result) if r.success else None,
        error=None if r.success else repr(r.result),
    )
