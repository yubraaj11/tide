"""Example Tide app: the shared instance, tasks, and worker entrypoint.

Imported by both the worker (`arq tide.example.app.WorkerSettings`) and the API
(`tide.example.api`). Replace the task bodies with real work.
"""

import asyncio
import logging
from typing import Any

from tide import Tide, continue_with
from tide.core.config import settings
from tide.adapters.queue.redis_settings import build_redis_settings

logger = logging.getLogger(__name__)

tide = Tide(
    redis_settings=build_redis_settings(settings),
    max_jobs=settings.worker_max_jobs,
    job_timeout=settings.worker_job_timeout,
    max_tries=settings.worker_max_tries,
    queue_read_limit=settings.worker_queue_read_limit,
    keep_result=settings.worker_keep_result,
    memory_limit_mb=settings.worker_memory_limit_mb,
)


# Fire-and-forget with automatic retries + exponential backoff.
@tide.task(max_tries=5)
async def send_welcome_email(ctx: dict[str, Any], user_id: int) -> str:
    logger.info("sending welcome email to user %s (attempt %s)", user_id, ctx.get("job_try"))
    await asyncio.sleep(0.1)  # stand-in for an SMTP/API call that may fail
    return f"emailed:{user_id}"


# Continuation: email_report is enqueued only if generate_report succeeds.
@tide.task(max_tries=3)
async def generate_report(ctx: dict[str, Any], report_id: int) -> str:
    logger.info("generating report %s", report_id)
    await asyncio.sleep(0.1)
    await continue_with(ctx, "email_report", report_id)
    return f"generated:{report_id}"


@tide.task(max_tries=5)
async def email_report(ctx: dict[str, Any], report_id: int) -> str:
    logger.info("emailing report %s", report_id)
    await asyncio.sleep(0.1)
    return f"emailed-report:{report_id}"


# Recurring (cron) job, daily at 02:00.
@tide.cron(hour=2, minute=0)
async def nightly_cleanup(ctx: dict[str, Any]) -> None:
    logger.info("running nightly cleanup")
    await asyncio.sleep(0.1)


# Worker entrypoint: arq tide.example.app.WorkerSettings
WorkerSettings = tide.worker_settings()
