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

    functions = {f.name: f for f in tide.worker_settings().functions}
    assert send.__tide_name__ == "emails.send"
    assert functions["emails.send"].max_tries == 2
    assert functions["emails.send"].timeout_s == 30
    assert functions["other"].max_tries == 5  # falls back to the instance default


def test_cron_registration():
    tide = Tide()

    @tide.cron(hour=2, minute=0)
    async def nightly(ctx):
        ...

    settings = tide.worker_settings()
    assert [c.name for c in settings.cron_jobs] == ["nightly"]
    assert settings.functions == []


def test_worker_settings_requires_tasks():
    with pytest.raises(RuntimeError, match="no tasks registered"):
        Tide().worker_settings()


def test_worker_settings_carries_instance_options():
    tide = Tide(
        max_jobs=3,
        job_timeout=60,
        max_tries=4,
        queue_read_limit=7,
        keep_result=10,
        shutdown_grace=45,
        queue_name="q",
    )

    @tide.task
    async def t(ctx):
        ...

    s = tide.worker_settings()
    assert (s.max_jobs, s.job_timeout, s.max_tries, s.queue_read_limit, s.keep_result) == (3, 60, 4, 7, 10)
    assert s.job_completion_wait == 45
    assert s.queue_name == "q"
    for hook in ("on_startup", "on_shutdown", "after_job_end"):
        assert callable(getattr(s, hook))


def test_from_env(monkeypatch):
    for name, value in {
        "REDIS_DSN": "redis://:secret@cache.internal:6380/2",
        "WORKER_MAX_JOBS": "4",
        "WORKER_JOB_TIMEOUT": "90",
        "WORKER_MAX_TRIES": "6",
        "WORKER_QUEUE_READ_LIMIT": "8",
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
    assert (s.redis_settings.host, s.redis_settings.port, s.redis_settings.database) == ("cache.internal", 6380, 2)
    assert s.redis_settings.password == "secret"
    assert (s.max_jobs, s.job_timeout, s.max_tries, s.queue_read_limit, s.keep_result) == (9, 90, 6, 8, 120)
    assert s.job_completion_wait == 30


def test_from_env_defaults(monkeypatch):
    for name in ("REDIS_DSN", "REDIS_HOST", "REDIS_PORT", "WORKER_MAX_JOBS", "WORKER_SHUTDOWN_GRACE"):
        monkeypatch.delenv(name, raising=False)
    tide = Tide.from_env()

    @tide.task
    async def t(ctx):
        ...

    s = tide.worker_settings()
    assert (s.redis_settings.host, s.redis_settings.port) == ("localhost", 6379)
    assert s.max_jobs == 10
    assert s.job_completion_wait == 0


async def test_enqueue_rejects_unregistered_callables():
    async def not_a_task(ctx):
        ...

    with pytest.raises(TypeError, match="@tide.task"):
        await Tide().enqueue(not_a_task)
