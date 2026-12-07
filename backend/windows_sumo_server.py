"""Windows-only SUMO and KEPServer API, separate from the Docker PyASM API.

Run with one Uvicorn worker because SUMO job/session state is in process memory.
"""
from fastapi import FastAPI

from api.sumo import router as sumo_router
from api.live_sumo import router as live_sumo_router
from api.kepserver import router as kepserver_router

app = FastAPI(
    title="Windows SUMO Service",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.include_router(sumo_router, prefix="/api")
app.include_router(live_sumo_router, prefix="/api")
app.include_router(kepserver_router, prefix="/api")


@app.get("/api/sumo/health")
def health():
    return {"status": "ok", "service": "windows-sumo"}
