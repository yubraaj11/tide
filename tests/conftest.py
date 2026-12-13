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

import pytest
from arq.connections import RedisSettings
from arq.worker import create_worker
from redis.asyncio import Redis
from redis.exceptions import RedisError

from tide import Tide

REDIS_URL = os.getenv("TIDE_TEST_REDIS_URL", "redis://localhost:6379/15")

_redis_checked: str | None = None  # None = not yet checked, "" = usable, else skip reason


async def _check_redis() -> str:
    client = Redis.from_url(REDIS_URL)
    try:
        await asyncio.wait_for(client.ping(), timeout=1)
        if await client.dbsize():
            return f"test database {REDIS_URL} is not empty; refusing to flush it"
        return ""
    except (RedisError, OSError, TimeoutError) as exc:  # unreachable, auth error, slow to answer
        return f"Redis not available at {REDIS_URL}: {exc!r}"
    finally:
        await client.aclose()


@pytest.fixture
async def redis_client() -> AsyncIterator[Redis]:
    global _redis_checked
    if _redis_checked is None:
        _redis_checked = await _check_redis()
    if _redis_checked:
        pytest.skip(_redis_checked)
    client = Redis.from_url(REDIS_URL)
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()


@pytest.fixture
async def tide(redis_client: Redis) -> AsyncIterator[Tide]:
    """A Tide on the test database with a unique queue name."""
    app = Tide(
        redis_settings=RedisSettings.from_dsn(REDIS_URL),
        queue_name=f"tide-test:{uuid.uuid4().hex}",
    )
    try:
        yield app
    finally:
        await app.close()


async def run_worker_until_idle(tide: Tide) -> None:
    """Run an in-process arq worker in burst mode: it exits once the queue is empty."""
    worker = create_worker(tide.worker_settings(), burst=True, handle_signals=False, poll_delay=0.01)
    try:
        await worker.main()
    finally:
        await worker.close()
