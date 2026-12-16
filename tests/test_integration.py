"""End-to-end against a real Redis and an in-process arq worker.

Skipped automatically when Redis is unavailable (see conftest.py).
"""

import httpx
import pytest
from fastapi import FastAPI

from tide import JobState, continue_with
from tide.adapters.api.dashboard import create_dashboard_router
from tide.adapters.api.monitoring import create_monitoring_router

from .conftest import run_worker_until_idle

pytestmark = pytest.mark.usefixtures("redis_client")


async def test_enqueue_runs_and_succeeds(tide):
    @tide.task
    async def double(ctx, x):
        return x * 2

    job_id = await tide.enqueue(double, 21)
    assert (await tide.get_status(job_id)).state is JobState.QUEUED

    await run_worker_until_idle(tide)

    info = await tide.get_status(job_id)
    assert info.state is JobState.SUCCEEDED
    assert info.result == "42"


async def test_enqueue_by_name_and_kwargs(tide):
    @tide.task(name="greet")
    async def greet(ctx, *, name):
        return f"hi {name}"

    job_id = await tide.enqueue("greet", name="ada")
    await run_worker_until_idle(tide)
    assert (await tide.get_status(job_id)).result == "'hi ada'"


async def test_flaky_task_retries_then_succeeds(tide):
    attempts = []

    @tide.task(max_tries=3, base_delay=0.01)
    async def flaky(ctx):
        attempts.append(ctx["job_try"])
        if len(attempts) < 3:
            raise ConnectionError("transient")
        return "ok"

    job_id = await tide.enqueue(flaky)
    await run_worker_until_idle(tide)

    assert attempts == [1, 2, 3]
    assert (await tide.get_status(job_id)).state is JobState.SUCCEEDED


async def test_task_failing_every_time_ends_failed(tide):
    attempts = []

    @tide.task(max_tries=2, base_delay=0.01)
    async def broken(ctx):
        attempts.append(ctx["job_try"])
        raise ValueError("always")

    job_id = await tide.enqueue(broken)
    await run_worker_until_idle(tide)

    info = await tide.get_status(job_id)
    assert attempts == [1, 2]
    assert info.state is JobState.FAILED
    assert "always" in info.error


async def test_continuation_runs_only_after_success(tide):
    ran = []

    @tide.task(retries=False)
    async def first(ctx, ok):
        ran.append(("first", ok))
        if not ok:
            raise RuntimeError("stop")
        await continue_with(ctx, "second", ok)

    @tide.task
    async def second(ctx, value):
        ran.append(("second", value))

    await tide.enqueue(first, True)
    await tide.enqueue(first, False)
    await run_worker_until_idle(tide)

    assert sorted(ran) == [("first", False), ("first", True), ("second", True)]


async def test_duplicate_job_id_is_deduplicated(tide):
    @tide.task
    async def once(ctx):
        return 1

    assert await tide.enqueue(once, job_id="only-once") == "only-once"
    assert await tide.enqueue(once, job_id="only-once") is None


async def test_stats_and_queued_jobs(tide):
    @tide.task
    async def noop(ctx):
        return None

    await tide.enqueue(noop, job_id="now-1")
    await tide.enqueue(noop, job_id="now-2")
    await tide.enqueue(noop, job_id="later", delay=3600)

    assert await tide.stats() == {"queued": 2, "deferred": 1, "in_progress": 0}

    records = {r.job_id: r for r in await tide.queued_jobs()}
    assert set(records) == {"now-1", "now-2", "later"}
    assert records["later"].state is JobState.DEFERRED
    assert records["now-1"].state is JobState.QUEUED
    assert records["now-1"].function == "noop"


async def test_job_enqueued_in_the_same_millisecond_counts_as_queued(tide, monkeypatch):
    # arq stamps jobs with round(now_ms); a job enqueued in the second half of
    # the current millisecond must still count as due, not deferred.
    frozen = 1_800_000_000.0006  # 0.6 ms past a millisecond boundary
    monkeypatch.setattr("arq.utils.time", lambda: frozen)
    monkeypatch.setattr("time.time", lambda: frozen)

    @tide.task
    async def noop(ctx):
        return None

    await tide.enqueue(noop, job_id="same-ms")

    assert await tide.stats() == {"queued": 1, "deferred": 0, "in_progress": 0}
    assert [r.state for r in await tide.queued_jobs()] == [JobState.QUEUED]


async def test_recent_results_lists_newest_first(tide):
    @tide.task(retries=False)
    async def maybe(ctx, ok):
        if not ok:
            raise ValueError("bad")
        return "good"

    await tide.enqueue(maybe, True, job_id="good-1")
    await tide.enqueue(maybe, False, job_id="bad-1")
    await run_worker_until_idle(tide)

    results = {r.job_id: r for r in await tide.recent_results()}
    assert results["good-1"].state is JobState.SUCCEEDED
    assert results["good-1"].result == "'good'"
    assert results["bad-1"].state is JobState.FAILED
    assert "bad" in results["bad-1"].error
    assert len(await tide.recent_results(limit=1)) == 1


async def test_get_job_follows_a_job_from_queued_to_finished(tide):
    @tide.task
    async def add(ctx, a, b):
        return a + b

    assert await tide.get_job("nope") is None

    job_id = await tide.enqueue(add, 1, 2)
    waiting = await tide.get_job(job_id)
    assert (waiting.state, waiting.function, waiting.result) == (JobState.QUEUED, "add", None)
    assert waiting.scheduled_at is not None and waiting.finish_time is None

    await run_worker_until_idle(tide)

    done = await tide.get_job(job_id)
    assert (done.state, done.function, done.job_try, done.result) == (JobState.SUCCEEDED, "add", 1, "3")
    assert done.finish_time is not None


async def test_http_monitoring_and_dashboard(tide):
    @tide.task
    async def hello(ctx):
        return "hello"

    job_id = await tide.enqueue(hello)
    await run_worker_until_idle(tide)

    app = FastAPI()
    app.include_router(create_monitoring_router(tide))
    app.include_router(create_dashboard_router(tide))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        status = await client.get(f"/jobs/{job_id}")
        assert status.status_code == 200
        assert status.json()["state"] == "succeeded"
        assert (await client.get("/jobs/does-not-exist")).status_code == 404
        assert (await client.get("/jobs/stats")).json() == {"queued": 0, "deferred": 0, "in_progress": 0}
        # the burst worker deletes its health key on shutdown
        assert (await client.get("/jobs/health")).status_code == 503

        page = await client.get("/tide")
        assert page.status_code == 200
        assert job_id in page.text
        assert job_id in (await client.get("/tide/live")).text
        detail = (await client.get("/tide/job/live", params={"job_id": job_id})).text
        assert "succeeded" in detail and "&#x27;hello&#x27;" in detail
