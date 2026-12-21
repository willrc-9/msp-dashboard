"""FastAPI entry point.

Run:  uvicorn backend.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, settings
from .store import store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("msp-dashboard")

STATIC_DIR = ROOT / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("Starting in %s mode", "MOCK" if settings.mock else "LIVE")
    await store.start()
    yield
    await store.stop()


app = FastAPI(title="MSP Operations Dashboard", lifespan=lifespan)


@app.get("/api/dashboard")
async def api_dashboard(force: bool = Query(False, description="Refresh from the source APIs now")):
    """Unassigned queue, SLA countdown and stale tickets, plus metadata."""
    return await store.get_dashboard(force)


@app.get("/api/knowledge-gaps")
async def api_knowledge_gaps(force: bool = Query(False)):
    """Top-N documentation gaps for the current month, plus monthly stats."""
    return await store.get_gaps(force)


@app.get("/api/health")
async def api_health():
    """Status, mock-mode flag and last sync time."""
    return store.health()


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
