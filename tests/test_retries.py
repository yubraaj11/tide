import pytest
from arq.worker import Retry

from tide import continue_with, with_retries


async def _call(task, job_try: int):
    return await task({"job_try": job_try, "job_id": "j1"})


async def test_success_passes_result_through():
    @with_retries(max_tries=3)
    async def ok(ctx):
        return "done"

    assert await _call(ok, 1) == "done"


async def test_failure_before_limit_becomes_retry_with_backoff():
    @with_retries(max_tries=5, base_delay=2.0, max_delay=600.0)
    async def boom(ctx):
        raise ValueError("nope")

    for job_try, upper in [(1, 2.0), (2, 4.0), (3, 8.0)]:
        with pytest.raises(Retry) as info:
            await _call(boom, job_try)
        defer_s = info.value.defer_score / 1000
        assert upper / 2 <= defer_s <= upper  # jitter keeps it in the upper half
        assert isinstance(info.value.__cause__, ValueError)


async def test_backoff_is_capped_by_max_delay():
    @with_retries(max_tries=50, base_delay=2.0, max_delay=10.0)
    async def boom(ctx):
        raise ValueError

    with pytest.raises(Retry) as info:
        await _call(boom, 20)
    assert info.value.defer_score <= 10_000


async def test_last_attempt_raises_original_exception():
    @with_retries(max_tries=3)
    async def boom(ctx):
        raise ValueError("final")

    with pytest.raises(ValueError, match="final"):
        await _call(boom, 3)


async def test_explicit_retry_from_task_is_not_rewrapped():
    @with_retries(max_tries=3)
    async def asks_for_retry(ctx):
        raise Retry(defer=42)

    with pytest.raises(Retry) as info:
        await _call(asks_for_retry, 1)
    assert info.value.defer_score == 42_000


async def test_exceptions_outside_on_are_not_retried():
    @with_retries(max_tries=3, on=(ValueError,))
    async def boom(ctx):
        raise KeyError("not retried")

    with pytest.raises(KeyError):
        await _call(boom, 1)


async def test_continue_with_enqueues_on_ctx_pool():
    calls = []

    class FakePool:
        async def enqueue_job(self, function, *args, **kwargs):
            calls.append((function, args, kwargs))

            class Job:
                job_id = "next-1"

            return Job()

    assert await continue_with({"redis": FakePool()}, "next_task", 7, flag=True) == "next-1"
    assert calls == [("next_task", (7,), {"flag": True})]
