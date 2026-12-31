"""Optional FastAPI integration: a minimal, read-only HTML dashboard.

    from fastapi import FastAPI
    from tide.adapters.api.dashboard import create_dashboard_router

    app = FastAPI()
    app.include_router(create_dashboard_router(tide))   # -> /tide

The page shows queue counters, worker health, waiting jobs and recent results.
It polls a small HTML fragment every few seconds and swaps it in place,
highlighting tiles and rows that changed (a plain meta refresh is the no-JS
fallback). Each job id links to a live detail view. It has no write actions, but it does
show job results and errors: mount it behind your own auth (e.g.
`dependencies=[Depends(require_admin)]` on `include_router`).
"""

from datetime import datetime
from html import escape
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from tide.app import Tide
from tide.domain.models.jobs import JobRecord, JobState

_MAX_CELL = 120  # characters of a result/error shown in a table cell

# Brand mark, inlined so the dashboard stays a single response with no static files.
_MARK = (
    '<path d="M79 45A31 31 0 0 0 22 33" fill="none" stroke="currentColor" stroke-width="9" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M32.2 38.3L15.9 47.9L10.8 29.7Z" fill="currentColor" stroke="currentColor" '
    'stroke-width="6" stroke-linejoin="round"/>'
    '<path d="M6 68C20 54 34 54 48 68S76 82 90 68V78A12 12 0 0 1 78 90H18A12 12 0 0 1 6 78Z" '
    'fill="currentColor"/>'
)
_LOGO = f'<svg viewBox="0 0 96 96" width="24" height="24" color="#74A9FF" aria-hidden="true">{_MARK}</svg>'
_FAVICON = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
    '<rect width="96" height="96" rx="22" fill="#F3F1EA"/>'
    f'<g color="#1F5FC4" transform="translate(13.4 12.4) scale(.72)">{_MARK}</g></svg>'
)

_CSS = """
body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;color:#1d2330;background:#f6f7f9}
header{background:#123247;color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center}
header h1{font-size:18px;margin:0;font-weight:600;display:flex;gap:8px;align-items:center}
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
#status{font-size:12px;opacity:.8}#status.err{color:#ffb4b4;opacity:1}
#pause{background:#2a5470}
.changed,.changed td{animation:flash 2.5s ease-out}
@keyframes flash{from{background:#fff3b0}}
dl{display:grid;grid-template-columns:max-content 1fr;gap:6px 16px;background:#fff;border:1px solid #dfe3e8;
padding:12px 16px;margin:0}
dt{color:#5b6472;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
dd{margin:0}
"""


def create_dashboard_router(
    tide: Tide, *, prefix: str = "/tide", limit: int = 50, refresh_seconds: int = 5
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["dashboard"], include_in_schema=False)

    def job_link(job_id: str) -> str:
        return f'<a href="{escape(prefix)}/job?job_id={quote(job_id)}">{escape(job_id)}</a>'

    async def overview() -> str:
        stats = await tide.stats()
        health = await tide.health()
        queued = await tide.queued_jobs(limit)
        results = await tide.recent_results(limit)

        tiles = "".join(
            f'<div class="tile" data-key="tile:{escape(label)}">'
            f"<b>{escape(str(value))}</b><span>{escape(label)}</span></div>"
            for label, value in [
                ("queued", stats.get("queued", 0)),
                ("in progress", stats.get("in_progress", 0)),
                ("deferred", stats.get("deferred", 0)),
                ("worker", "online" if health else "no signal"),
            ]
        )
        health_line = f"<p><code>{escape(health)}</code></p>" if health else ""
        return (
            f'<div class="tiles">{tiles}</div>{health_line}'
            f"<h2>Waiting jobs</h2>{_queued_table(queued, job_link)}"
            f"<h2>Recent results</h2>{_results_table(results, job_link)}"
        )

    async def detail(job_id: str) -> str:
        return _detail(await tide.get_job(job_id))

    @router.get("", response_class=HTMLResponse)
    async def index() -> str:
        return _page(prefix, "", await overview(), f"{prefix}/live", refresh_seconds)

    @router.get("/live", response_class=HTMLResponse)
    async def index_live() -> str:
        return await overview()

    @router.get("/job", response_class=HTMLResponse)
    async def job_detail(job_id: str = Query(..., min_length=1)) -> str:
        static = f'<p><a href="{escape(prefix)}">&larr; back</a></p><h2>Job <code>{escape(job_id)}</code></h2>'
        live_src = f"{prefix}/job/live?job_id={quote(job_id)}"
        return _page(prefix, static, await detail(job_id), live_src, refresh_seconds)

    @router.get("/job/live", response_class=HTMLResponse)
    async def job_detail_live(job_id: str = Query(..., min_length=1)) -> str:
        return await detail(job_id)

    return router


# Polls #live's data-src, swaps the fragment in, and flashes every [data-key]
# element whose text differs from the previous poll. Skips polls while paused
# or while the tab is hidden.
_LIVE_JS = """
(()=>{const m=document.getElementById('live'),s=document.getElementById('status'),
b=document.getElementById('pause');let paused=false,seen=snap();b.hidden=false;s.textContent='live';
function snap(){const o={};m.querySelectorAll('[data-key]').forEach(e=>o[e.dataset.key]=e.textContent);return o}
b.onclick=()=>{paused=!paused;b.textContent=paused?'Resume':'Pause';s.textContent=paused?'paused':'live'};
async function tick(){if(paused||document.hidden)return;
try{const r=await fetch(m.dataset.src,{cache:'no-store'});if(!r.ok)throw r.status;m.innerHTML=await r.text();
m.querySelectorAll('[data-key]').forEach(e=>{if(seen[e.dataset.key]!==e.textContent)e.classList.add('changed')});
seen=snap();s.className='';s.textContent='live \u00b7 updated '+new Date().toLocaleTimeString()}
catch(e){s.className='err';s.textContent='connection lost, retrying'}}
setInterval(tick,INTERVAL_MS)})();
"""


def _page(prefix: str, static: str, live: str, live_src: str, refresh_seconds: int) -> str:
    """Page shell: `static` stays put, `live` is re-fetched from `live_src` while the page is open."""
    main = f'<main>{static}<div id="live" data-src="{escape(live_src)}">{live}</div></main>'
    js = _LIVE_JS.replace("INTERVAL_MS", str(int(refresh_seconds * 1000)))
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<noscript><meta http-equiv="refresh" content="{int(refresh_seconds)}"></noscript>'
        f'<link rel="icon" href="{_FAVICON}">'
        f"<title>tide-jobs dashboard</title><style>{_CSS}</style></head><body>"
        f'<header><h1>{_LOGO}tide-jobs</h1><span id="status"></span><button id="pause" hidden>Pause</button>'
        f'<form action="{escape(prefix)}/job" method="get">'
        f'<input name="job_id" placeholder="Look up a job id" required>'
        f"<button>Find</button></form></header>{main}<script>{js}</script></body></html>"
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
        f'<tr data-key="q:{escape(r.job_id)}"><td class="mono">{job_link(r.job_id)}</td>'
        f"<td>{escape(r.function)}</td><td>{_state(r.state)}</td><td>{_time(r.enqueue_time)}</td>"
        f"<td>{_time(r.scheduled_at)}</td><td>{r.job_try or ''}</td></tr>"
        for r in records
    ]
    return _table(["Job id", "Function", "State", "Enqueued", "Runs at", "Try"], rows, "No waiting jobs.")


def _results_table(records: list[JobRecord], job_link) -> str:
    rows = [
        f'<tr data-key="r:{escape(r.job_id)}"><td class="mono">{job_link(r.job_id)}</td>'
        f"<td>{escape(r.function)}</td><td>{_state(r.state)}</td><td>{_time(r.finish_time)}</td>"
        f"<td>{r.job_try or ''}</td>"
        f'<td class="mono">{_short(r.error if r.state is JobState.FAILED else r.result)}</td></tr>'
        for r in records
    ]
    return _table(
        ["Job id", "Function", "State", "Finished", "Tries", "Result / error"], rows, "No stored results."
    )


def _detail(record: JobRecord | None) -> str:
    if record is None:
        return (
            f"<p>{_state(JobState.NOT_FOUND)} No job with this id. It never existed, or its result "
            "expired (results are kept for <code>keep_result</code> seconds).</p>"
        )
    fields = [
        ("State", _state(record.state)),
        ("Function", escape(record.function)),
        ("Try", str(record.job_try or "")),
        ("Enqueued", _time(record.enqueue_time)),
        ("Runs at", _time(record.scheduled_at)),
        ("Finished", _time(record.finish_time)),
        ("Result", f"<code>{escape(record.result)}</code>" if record.result is not None else ""),
        ("Error", f"<code>{escape(record.error)}</code>" if record.error is not None else ""),
    ]
    items = "".join(
        f'<dt>{escape(label)}</dt><dd data-key="f:{escape(label)}">{value}</dd>'
        for label, value in fields
        if value
    )
    return f"<dl>{items}</dl>"
