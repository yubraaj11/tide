import pytest

from tide import Tide


def test_task_registration_returns_original_function():
    tide = Tide()

    async def send(ctx, user_id):
        return user_id

    registered = tide.task(send)
    assert registered is send
    assert send.__tide_name__ == "send"


def test_task_custom_name_and_tries_reach_worker_settings():
    tide = Tide(max_tries=5)

    @tide.task(name="emails.send", max_tries=2, timeout=30)
    async def send(ctx):
        ...

    @tide.task
    async def other(ctx):
        ...

    functions = tide.worker_settings().registry
    assert send.__tide_name__ == "emails.send"
    assert functions["emails.send"].max_tries == 2
    assert functions["emails.send"].timeout == 30
    assert functions["other"].max_tries == 5  # falls back to the instance default


def test_cron_registration():
    tide = Tide()

    @tide.cron(hour=2, minute=0)
    async def nightly(ctx):
        ...

    [job] = tide.worker_settings().registry.values()
    assert (job.fn_name, job.crontab, job.max_tries, job.ttl) == ("nightly", "0 0 2 * * * *", 1, 0)


def test_cron_rejects_unknown_options():
    with pytest.raises(TypeError, match="run_at_startup"):
        Tide().cron(run_at_startup=True)


def test_worker_settings_requires_tasks():
    with pytest.raises(RuntimeError, match="no tasks registered"):
        Tide().worker_settings()


def test_worker_settings_carries_instance_options():
    tide = Tide(
        max_jobs=3,
        job_timeout=60,
        max_tries=4,
        keep_result=10,
        shutdown_grace=45,
        queue_name="q",
    )

    @tide.task
    async def t(ctx):
        ...

    s = tide.worker_settings()
    assert (s.concurrency, s.grace_period, s.queue_name) == (3, 45, "q")
    assert s.prefetch == 3  # nothing is fetched before a slot is free
    task = s.registry["t"]
    assert (task.timeout, task.max_tries, task.ttl) == (60, 4, 10)


def test_from_env(monkeypatch):
    for name, value in {
        "REDIS_DSN": "redis://:secret@cache.internal:6380/2",
        "WORKER_MAX_JOBS": "4",
        "WORKER_JOB_TIMEOUT": "90",
        "WORKER_MAX_TRIES": "6",
        "WORKER_KEEP_RESULT": "120",
        "WORKER_MEMORY_LIMIT_MB": "400",
        "WORKER_SHUTDOWN_GRACE": "30",
    }.items():
        monkeypatch.setenv(name, value)

    tide = Tide.from_env(max_jobs=9)  # explicit override beats the env

    @tide.task
    async def t(ctx):
        ...

    s = tide.worker_settings()
    assert tide._redis_dsn == "redis://:secret@cache.internal:6380/2"
    assert (s.concurrency, s.grace_period) == (9, 30)
    task = s.registry["t"]
    assert (task.timeout, task.max_tries, task.ttl) == (90, 6, 120)


def test_from_env_defaults(monkeypatch):
    for name in ("REDIS_DSN", "REDIS_HOST", "REDIS_PORT", "WORKER_MAX_JOBS", "WORKER_SHUTDOWN_GRACE"):
        monkeypatch.delenv(name, raising=False)
    tide = Tide.from_env()

    @tide.task
    async def t(ctx):
        ...

    s = tide.worker_settings()
    assert tide._redis_dsn == "redis://localhost:6379/0"
    assert (s.concurrency, s.grace_period) == (10, 0)


async def test_enqueue_rejects_unregistered_callables():
    async def not_a_task(ctx):
        ...

    with pytest.raises(TypeError, match="@tide.task"):
        await Tide().enqueue(not_a_task)
