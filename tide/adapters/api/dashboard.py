"""Optional FastAPI integration: a minimal, read-only HTML dashboard.

    from fastapi import FastAPI
    from tide.adapters.api.dashboard import create_dashboard_router

    app = FastAPI()
    app.include_router(create_dashboard_router(tide))   # -> /tide

The page shows queue counters, worker health, waiting jobs and recent results,
and refreshes itself every few seconds. It has no write actions, but it does
show job results and errors: mount it behind your own auth (e.g.
`dependencies=[Depends(require_admin)]` on `include_router`).
"""

from datetime import datetime
from html import escape
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from tide.app import Tide
from tide.domain.models.jobs import JobInfo, JobRecord, JobState

_MAX_CELL = 120  # characters of a result/error shown in a table cell

_CSS = """
body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;color:#1d2330;background:#f6f7f9}
header{background:#123247;color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center}
header h1{font-size:18px;margin:0;font-weight:600}
header form{margin-left:auto;display:flex;gap:6px}
header input{padding:5px 8px;border:0;border-radius:4px;min-width:260px}
header button{padding:5px 12px;border:0;border-radius:4px;background:#3d8bd4;color:#fff;cursor:pointer}
main{padding:20px 24px;max-width:1200px}
.tiles{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:24px}
.tile{background:#fff;border:1px solid #dfe3e8;border-radius:6px;padding:12px 16px;min-width:140px}
.tile b{display:block;font-size:24px;font-weight:600}
.tile span{color:#5b6472;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
h2{font-size:15px;margin:24px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #dfe3e8}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #eef0f3;vertical-align:top}
th{background:#f0f2f5;font-weight:600;font-size:12px;color:#5b6472}
td.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;word-break:break-all}
.state{font-size:12px;font-weight:600;padding:1px 6px;border-radius:3px}
.succeeded{background:#dcf3e3;color:#146c35}.failed{background:#fbe0e0;color:#a11b1b}
.queued,.in_progress{background:#e1edfa;color:#1d5a99}.deferred{background:#f1ecda;color:#7a5f0c}
.not_found{background:#eceef1;color:#5b6472}
.empty{color:#5b6472;padding:12px;background:#fff;border:1px solid #dfe3e8}
a{color:#1d5a99}
"""


def create_dashboard_router(
    tide: Tide, *, prefix: str = "/tide", limit: int = 50, refresh_seconds: int = 5
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["dashboard"], include_in_schema=False)

    def job_link(job_id: str) -> str:
        return f'<a href="{escape(prefix)}/job?job_id={quote(job_id)}">{escape(job_id)}</a>'

    @router.get("", response_class=HTMLResponse)
    async def index() -> str:
        stats = await tide.stats()
        health = await tide.health()
        queued = await tide.queued_jobs(limit)
        results = await tide.recent_results(limit)

        tiles = "".join(
            f'<div class="tile"><b>{escape(str(value))}</b><span>{escape(label)}</span></div>'
            for label, value in [
                ("queued", stats.get("queued", 0)),
                ("in progress", stats.get("in_progress", 0)),
                ("deferred", stats.get("deferred", 0)),
                ("worker", "online" if health else "no signal"),
            ]
        )
        health_line = f"<p><code>{escape(health)}</code></p>" if health else ""
        body = (
            f'<div class="tiles">{tiles}</div>{health_line}'
            f"<h2>Waiting jobs</h2>{_queued_table(queued, job_link)}"
            f"<h2>Recent results</h2>{_results_table(results, job_link)}"
        )
        return _page(prefix, body, refresh_seconds)

    @router.get("/job", response_class=HTMLResponse)
    async def job_detail(job_id: str = Query(..., min_length=1)) -> str:
        info = await tide.get_status(job_id)
        body = (
            f'<p><a href="{escape(prefix)}">&larr; back</a></p>'
            f"<h2>Job <code>{escape(job_id)}</code></h2>{_info_table(info)}"
        )
        return _page(prefix, body, refresh_seconds=None)

    return router


def _page(prefix: str, body: str, refresh_seconds: int | None) -> str:
    refresh = f'<meta http-equiv="refresh" content="{refresh_seconds}">' if refresh_seconds else ""
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{refresh}'
        f"<title>Tide dashboard</title><style>{_CSS}</style></head><body>"
        f'<header><h1>Tide</h1><form action="{escape(prefix)}/job" method="get">'
        f'<input name="job_id" placeholder="Look up a job id" required>'
        f"<button>Find</button></form></header><main>{body}</main></body></html>"
    )


def _state(state: JobState) -> str:
    return f'<span class="state {state.value}">{escape(state.value)}</span>'


def _time(value: datetime | None) -> str:
    return escape(value.strftime("%Y-%m-%d %H:%M:%S %Z").strip()) if value else ""


def _short(value: str | None) -> str:
    if value is None:
        return ""
    if len(value) > _MAX_CELL:
        value = value[:_MAX_CELL] + "…"
    return escape(value)


def _table(headers: list[str], rows: list[str], empty: str) -> str:
    if not rows:
        return f'<div class="empty">{escape(empty)}</div>'
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    return f"<table><tr>{head}</tr>{''.join(rows)}</table>"


def _queued_table(records: list[JobRecord], job_link) -> str:
    rows = [
        f'<tr><td class="mono">{job_link(r.job_id)}</td><td>{escape(r.function)}</td>'
        f"<td>{_state(r.state)}</td><td>{_time(r.enqueue_time)}</td>"
        f"<td>{_time(r.scheduled_at)}</td><td>{r.job_try or ''}</td></tr>"
        for r in records
    ]
    return _table(["Job id", "Function", "State", "Enqueued", "Runs at", "Try"], rows, "No waiting jobs.")


def _results_table(records: list[JobRecord], job_link) -> str:
    rows = [
        f'<tr><td class="mono">{job_link(r.job_id)}</td><td>{escape(r.function)}</td>'
        f"<td>{_state(r.state)}</td><td>{_time(r.finish_time)}</td><td>{r.job_try or ''}</td>"
        f'<td class="mono">{_short(r.error if r.state is JobState.FAILED else r.result)}</td></tr>'
        for r in records
    ]
    return _table(
        ["Job id", "Function", "State", "Finished", "Tries", "Result / error"], rows, "No stored results."
    )


def _info_table(info: JobInfo) -> str:
    rows = [f"<tr><th>State</th><td>{_state(info.state)}</td></tr>"]
    if info.result is not None:
        rows.append(f'<tr><th>Result</th><td class="mono">{escape(info.result)}</td></tr>')
    if info.error is not None:
        rows.append(f'<tr><th>Error</th><td class="mono">{escape(info.error)}</td></tr>')
    return f"<table>{''.join(rows)}</table>"
