"""Example FastAPI app: enqueues jobs and exposes monitoring + the dashboard.

Run: uv run uvicorn tide.example.api:app
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from tide.adapters.api.dashboard import create_dashboard_router
from tide.adapters.api.monitoring import create_monitoring_router
from tide.core.logging_config import setup_logging
from tide.example.app import send_welcome_email, tide


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    await tide.connect()
    try:
        yield
    finally:
        await tide.close()


app = FastAPI(title="tide-jobs example", lifespan=lifespan)
app.include_router(create_monitoring_router(tide))   # JSON: /jobs/health, /jobs/stats, /jobs/{id}
app.include_router(create_dashboard_router(tide))    # HTML: /tide


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/jobs/example", status_code=202)
async def enqueue_example(user_id: int = 1) -> dict[str, str | None]:
    job_id = await tide.enqueue(send_welcome_email, user_id)
    return {"job_id": job_id}
