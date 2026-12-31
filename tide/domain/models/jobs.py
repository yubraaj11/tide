from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class JobState(str, Enum):
    """Lifecycle of a job, mirroring streaQ's states plus an explicit failed state.

    streaQ reports `done` for both success and failure; we split that into
    SUCCEEDED / FAILED using the stored result so callers see Hangfire-like
    states.
    """

    DEFERRED = "deferred"        # scheduled to run later
    QUEUED = "queued"            # waiting for a free worker
    IN_PROGRESS = "in_progress"  # currently executing
    SUCCEEDED = "succeeded"      # finished without error
    FAILED = "failed"            # finished with an error (retries exhausted)
    NOT_FOUND = "not_found"      # unknown / expired job id


@dataclass(frozen=True)
class JobInfo:
    job_id: str
    state: JobState
    result: str | None = None   # repr of the return value on success
    error: str | None = None    # repr of the exception on failure


@dataclass(frozen=True)
class JobRecord:
    """A row in a job listing (queued jobs or stored results), for dashboards."""

    job_id: str
    function: str
    state: JobState
    job_try: int | None = None
    enqueue_time: datetime | None = None
    scheduled_at: datetime | None = None  # when a queued job becomes runnable
    finish_time: datetime | None = None   # when a finished job completed
    result: str | None = None
    error: str | None = None
