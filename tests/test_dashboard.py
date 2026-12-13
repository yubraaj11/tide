"""Dashboard rendering against a stub Tide (no Redis needed)."""

from datetime import UTC, datetime

import httpx
from fastapi import FastAPI

from tide import JobInfo, JobRecord, JobState
from tide.adapters.api.dashboard import create_dashboard_router

NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


class StubTide:
    def __init__(self, health="ok line"):
        self._health = health

    async def stats(self):
        return {"queued": 3, "deferred": 1, "in_progress": 2}

    async def health(self):
        return self._health

    async def queued_jobs(self, limit):
        return [JobRecord("q-1", "send<script>", JobState.QUEUED, 1, NOW, NOW)]

    async def recent_results(self, limit):
        return [
            JobRecord("r-1", "ok_task", JobState.SUCCEEDED, 1, NOW, finish_time=NOW, result="'fine'"),
            JobRecord("r 2/x", "bad_task", JobState.FAILED, 5, NOW, finish_time=NOW, error="ValueError('<b>')"),
        ]

    async def get_status(self, job_id):
        if job_id == "missing":
            return JobInfo(job_id, JobState.NOT_FOUND)
        return JobInfo(job_id, JobState.FAILED, error="RuntimeError('<img>')")


def _client(stub) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(create_dashboard_router(stub))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_index_renders_stats_tables_and_escapes():
    async with _client(StubTide()) as client:
        resp = await client.get("/tide")
    assert resp.status_code == 200
    html = resp.text
    assert "<b>3</b><span>queued</span>" in html
    assert "<b>2</b><span>in progress</span>" in html
    assert "online" in html
    assert "send&lt;script&gt;" in html and "send<script>" not in html
    assert "ValueError(&#x27;&lt;b&gt;&#x27;)" in html
    assert 'href="/tide/job?job_id=r%202/x"' in html  # job ids are URL-quoted in links
    assert 'http-equiv="refresh"' in html


async def test_index_without_worker_signal():
    async with _client(StubTide(health=None)) as client:
        html = (await client.get("/tide")).text
    assert "no signal" in html


async def test_job_detail_escapes_error():
    async with _client(StubTide()) as client:
        resp = await client.get("/tide/job", params={"job_id": "x<1>"})
    assert resp.status_code == 200
    assert "x&lt;1&gt;" in resp.text
    assert "RuntimeError(&#x27;&lt;img&gt;&#x27;)" in resp.text


async def test_job_detail_requires_id():
    async with _client(StubTide()) as client:
        resp = await client.get("/tide/job")
    assert resp.status_code == 422
