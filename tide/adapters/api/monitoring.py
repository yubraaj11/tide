"""Optional FastAPI integration: a monitoring router built from a Tide instance.

    from fastapi import FastAPI
    from tide.adapters.api.monitoring import create_monitoring_router

    app = FastAPI()
    app.include_router(create_monitoring_router(tide))

Requires `fastapi` (a dependency of this project, but not imported by the core
`tide` package, so pure producers/workers don't pull it in).
"""

from fastapi import APIRouter, HTTPException

from tide.app import Tide
from tide.domain.models.jobs import JobInfo, JobState


def create_monitoring_router(tide: Tide, *, prefix: str = "/jobs") -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["jobs"])

    @router.get("/health")
    async def health() -> dict[str, str | None]:
        line = await tide.health()
        if line is None:
            raise HTTPException(status_code=503, detail="no worker health signal")
        return {"health": line}

    @router.get("/stats")
    async def stats() -> dict[str, int]:
        return await tide.stats()

    @router.get("/{job_id}", response_model=JobInfo)
    async def job_status(job_id: str) -> JobInfo:
        info = await tide.get_status(job_id)
        if info.state is JobState.NOT_FOUND:
            raise HTTPException(status_code=404, detail="job not found")
        return info

    return router
