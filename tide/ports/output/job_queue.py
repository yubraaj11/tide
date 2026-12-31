from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from tide.domain.models.jobs import JobInfo, JobRecord


@runtime_checkable
class JobQueuePort(Protocol):
    """Producer-side contract for enqueuing and inspecting background jobs.

    Adapters (e.g. the streaQ/Redis implementation) fulfil this; the application
    and API layers depend only on this port.
    """

    async def enqueue(
        self,
        function: str,
        *args: Any,
        job_id: str | None = None,
        delay: float | None = None,
        run_at: datetime | None = None,
        **kwargs: Any,
    ) -> str | None:
        """Enqueue `function` to run on a worker.

        - `delay`: run after this many seconds (delayed job).
        - `run_at`: run at this absolute time.
        - `job_id`: explicit id; enqueuing the same id again is a no-op
          (deduplication), in which case None is returned.

        Returns the job id, or None if it was deduplicated.
        """
        ...

    async def get_status(self, job_id: str) -> JobInfo:
        """Return the current state (and result/error) of a job."""
        ...

    async def stats(self) -> dict[str, int]:
        """Return queue counters (queued / deferred / in_progress) for monitoring."""
        ...

    async def queued_jobs(self, limit: int = 50) -> list[JobRecord]:
        """Return up to `limit` jobs waiting in the queue, soonest first."""
        ...

    async def recent_results(self, limit: int = 50) -> list[JobRecord]:
        """Return up to `limit` stored results of finished jobs, newest first."""
        ...

    async def get_job(self, job_id: str) -> JobRecord | None:
        """Return the full record of one job (waiting, running or finished), or None if unknown."""
        ...

    async def health(self) -> str | None:
        """Return the worker's last health-check line, or None if absent."""
        ...
