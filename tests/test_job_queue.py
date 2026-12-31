import pytest
from coredis.exceptions import ResponseError
from streaq.types import Streaq

from tide.adapters.queue.job_queue import StreaqJobQueue


class FakeTask:
    id = "job-1"

    def __init__(self, *errors):
        self.errors = list(errors)

    def start(self, **options):
        return self

    def __await__(self):
        if self.errors:
            raise self.errors.pop(0)
        return self
        yield


class FakeWorker:
    def __init__(self, task):
        self.task, self.redis, self.loaded = task, self, []

    def enqueue_unsafe(self, function, *args, **kwargs):
        return self.task

    async def function_load(self, code, replace):
        self.loaded.append(code)


async def test_enqueue_reloads_streaq_functions_after_redis_lost_them():
    worker = FakeWorker(FakeTask(ResponseError("Function not found")))
    assert await StreaqJobQueue(worker).enqueue("t") == "job-1"
    assert worker.loaded == [Streaq.CODE]


async def test_enqueue_does_not_hide_other_redis_errors():
    worker = FakeWorker(FakeTask(ResponseError("OOM command not allowed")))
    with pytest.raises(ResponseError, match="OOM"):
        await StreaqJobQueue(worker).enqueue("t")
    assert worker.loaded == []
