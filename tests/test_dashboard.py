"""Dashboard rendering against a stub Tide (no Redis needed)."""

from datetime import UTC, datetime

import httpx
from fastapi import FastAPI

from tide import JobRecord, JobState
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

    async def get_job(self, job_id):
        if job_id == "missing":
            return None
        return JobRecord(
            job_id, "bad<task>", JobState.FAILED, 2, NOW, finish_time=NOW, error="RuntimeError('<img>')"
        )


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
    assert 'data-src="/tide/live"' in html and "setInterval(tick,5000)" in html
    assert '<noscript><meta http-equiv="refresh" content="5"></noscript>' in html
    assert 'data-key="tile:queued"' in html and 'data-key="r:r 2/x"' in html


async def test_page_has_inline_logo_and_favicon():
    async with _client(StubTide()) as client:
        html = (await client.get("/tide")).text
    assert '<link rel="icon" href="data:image/svg+xml,%3Csvg' in html
    assert "<h1><svg" in html and "</svg>tide-jobs</h1>" in html


async def test_live_fragment_is_just_the_changing_part():
    async with _client(StubTide()) as client:
        resp = await client.get("/tide/live")
    assert resp.status_code == 200
    assert "<b>3</b><span>queued</span>" in resp.text and "send&lt;script&gt;" in resp.text
    assert "<html" not in resp.text and "<script>" not in resp.text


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
    assert "bad&lt;task&gt;" in resp.text and "<dd data-key=\"f:Try\">2</dd>" in resp.text
    assert 'data-src="/tide/job/live?job_id=x%3C1%3E"' in resp.text


async def test_job_detail_live_and_not_found():
    async with _client(StubTide()) as client:
        live = await client.get("/tide/job/live", params={"job_id": "x"})
        missing = await client.get("/tide/job/live", params={"job_id": "missing"})
    assert "<dl>" in live.text and "<html" not in live.text
    assert "not_found" in missing.text and "No job with this id" in missing.text


async def test_job_detail_requires_id():
    async with _client(StubTide()) as client:
        resp = await client.get("/tide/job")
    assert resp.status_code == 422
