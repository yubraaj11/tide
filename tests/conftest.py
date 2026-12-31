"""Shared fixtures.

Integration tests need a Redis server. They use TIDE_TEST_REDIS_URL (default
redis://localhost:6379/15) and are skipped if it is unreachable. To avoid
touching real data they also skip if that database is not empty at start, and
they flush it between tests.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from anyio import create_task_group
from coredis import Redis
from coredis.exceptions import RedisError

from tide import Tide

REDIS_URL = os.getenv("TIDE_TEST_REDIS_URL", "redis://localhost:6379/15")

_redis_checked: str | None = None  # None = not yet checked, "" = usable, else skip reason


async def _check_redis() -> str:
    try:
        async with asyncio.timeout(1), Redis.from_url(REDIS_URL) as client:
            if await client.dbsize():
                return f"test database {REDIS_URL} is not empty; refusing to flush it"
        return ""
    except* (RedisError, OSError, TimeoutError) as exc:  # unreachable, auth error, slow to answer
        reason = f"Redis not available at {REDIS_URL}: {exc.exceptions!r}"
    return reason


@pytest.fixture
async def redis_client() -> AsyncIterator[None]:
    global _redis_checked
    if _redis_checked is None:
        _redis_checked = await _check_redis()
    if _redis_checked:
        pytest.skip(_redis_checked)
    yield
    async with Redis.from_url(REDIS_URL) as client:
        await client.flushdb()


@pytest.fixture
async def tide(redis_client: None) -> AsyncIterator[Tide]:
    """A Tide on the test database with a unique queue name."""
    app = Tide(
        redis_dsn=REDIS_URL,
        queue_name=f"tide-test:{uuid.uuid4().hex}",
    )
    try:
        yield app
    finally:
        await app.close()


async def run_worker_until_idle(tide: Tide) -> None:
    """Run an in-process streaQ worker until nothing is running, waiting or about to be retried.

    (streaQ's own burst mode exits without waiting for scheduled retries.)
    """
    async with asyncio.timeout(20), create_task_group() as tg:
        await tg.start(tide.worker_settings().run_async)
        while await _has_work(tide):
            await asyncio.sleep(0.02)
        tg.cancel_scope.cancel()


async def _has_work(tide: Tide) -> bool:
    stats = await tide.stats()
    if stats["queued"] or stats["in_progress"]:
        return True
    soon = datetime.now(UTC) + timedelta(seconds=5)
    return any(job.scheduled_at < soon for job in await tide.queued_jobs())
