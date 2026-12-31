"""Tide: durable, OOM-resilient background job processing.

Public API:

    from tide import Tide, Retry, continue_with, with_retries, JobInfo, JobRecord, JobState

FastAPI integration is opt-in (requires fastapi) and imported separately:

    from tide.adapters.api.monitoring import create_monitoring_router
"""

from tide.adapters.queue.retries import Retry, continue_with, with_retries
from tide.app import Tide
from tide.domain.models.jobs import JobInfo, JobRecord, JobState

__all__ = ["JobInfo", "JobRecord", "JobState", "Retry", "Tide", "continue_with", "with_retries"]
