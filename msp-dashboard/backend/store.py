"""In-memory cache + background polling.

The browser only ever reads this snapshot, so external APIs are hit on the
backend's schedule (REFRESH_SECONDS), never once per page view. If a source
fails, the last good data keeps being served and the error is reported in `meta`.
"""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from . import analysis, dashboard
from .config import ROOT, settings
from .services import connectwise, hudu
from .timeutil import iso_z, now_utc, to_ms
from datetime import datetime, timezone

log = logging.getLogger(__name__)

FORCE_COOLDOWN_SECONDS = 10  # "Refresh Now" can't hammer the upstream APIs


def describe_error(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        hint = {401: "Check the API credentials.", 403: "The API user lacks permission.",
                404: "Check the base URL."}.get(code, "")
        return f"HTTP {code} from {exc.request.url.host}. {hint}".strip()
    if isinstance(exc, httpx.TimeoutException):
        return "The request timed out."
    if isinstance(exc, httpx.RequestError):
        return f"Could not connect: {exc.__class__.__name__}."
    return str(exc)[:240] or exc.__class__.__name__


LOGO_FILES = ("logo.svg", "logo.png", "logo.webp")


def branding() -> dict:
    """Company name and logo for the header.

    COMPANY_LOGO_URL wins. Otherwise a static/logo.svg, logo.png or logo.webp is
    used if one exists (with its modification time appended so a replaced file
    shows up without a hard refresh). None means "show the title text only".
    """
    logo = settings.company_logo_url or None
    if not logo:
        for name in LOGO_FILES:
            path = ROOT / "static" / name
            if path.is_file():
                logo = f"/static/{name}?v={int(path.stat().st_mtime)}"
                break
    return {"company_name": settings.company_name, "company_logo_url": logo}


class Store:
    def __init__(self) -> None:
        self._dash: dict | None = None
        self._gaps: dict | None = None
        self._dash_at: float | None = None
        self._gaps_at: float | None = None
        self._errors: dict[str, dict] = {}
        self._lock_dash = asyncio.Lock()
        self._lock_gaps = asyncio.Lock()
        self._last_force = {"dashboard": 0.0, "gaps": 0.0}
        self._tasks: list[asyncio.Task] = []
        self.started_at = time.time()

    # ---- lifecycle -----------------------------------------------------------
    async def start(self) -> None:
        await asyncio.gather(self.refresh_dashboard(), self.refresh_gaps())
        self._tasks = [
            asyncio.create_task(self._loop(self.refresh_dashboard, settings.refresh_seconds)),
            asyncio.create_task(self._loop(self.refresh_gaps, settings.knowledge_refresh_seconds)),
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    @staticmethod
    async def _loop(fn, interval: int) -> None:
        while True:
            await asyncio.sleep(interval)
            await fn()

    # ---- errors --------------------------------------------------------------
    def _set_error(self, key: str, source: str, panel: str, exc: BaseException) -> None:
        log.warning("%s failed: %s", key, describe_error(exc))
        self._errors[key] = {"source": source, "panel": panel, "message": describe_error(exc)}

    def _clear_error(self, key: str) -> None:
        self._errors.pop(key, None)

    # ---- refreshers (never raise) ---------------------------------------------
    async def refresh_dashboard(self) -> None:
        async with self._lock_dash:
            try:
                tickets = await connectwise.fetch_open_tickets()
                self._dash = dashboard.build_dashboard(tickets, to_ms(now_utc()))
                self._dash_at = time.time()
                self._clear_error("dashboard:connectwise")
            except Exception as exc:  # noqa: BLE001 - keep serving last good data
                self._set_error("dashboard:connectwise", "ConnectWise", "wallboard", exc)

    async def refresh_gaps(self) -> None:
        async with self._lock_gaps:
            now = now_utc()
            closed, articles = await asyncio.gather(
                connectwise.fetch_closed_this_month(now), hudu.fetch_articles(),
                return_exceptions=True)
            ok = True
            for key, source, result in (("gaps:connectwise", "ConnectWise", closed),
                                        ("gaps:hudu", "Hudu", articles)):
                if isinstance(result, BaseException):
                    self._set_error(key, source, "knowledge gaps", result)
                    ok = False
                else:
                    self._clear_error(key)
            if ok:
                self._gaps = analysis.build_gaps(closed, articles, now)
                self._gaps_at = time.time()

    # ---- public snapshots ------------------------------------------------------
    def meta(self, synced_at: float | None) -> dict:
        now = now_utc()
        return {
            "mode": "mock" if settings.mock else "live",
            "server_time_ms": to_ms(now),
            "synced_at": iso_z(datetime.fromtimestamp(synced_at, timezone.utc)) if synced_at else None,
            "synced_ms": int(synced_at * 1000) if synced_at else None,
            "refresh_seconds": settings.refresh_seconds,
            "errors": list(self._errors.values()),
            **branding(),
            "thresholds": {
                "fire_warn_minutes": settings.fire_warn_minutes,
                "fire_crit_minutes": settings.fire_crit_minutes,
                "sla_warn_minutes": settings.sla_warn_minutes,
                "stale_days": settings.stale_days,
            },
        }

    async def _maybe_force(self, which: str, refresh) -> None:
        if time.time() - self._last_force[which] >= FORCE_COOLDOWN_SECONDS:
            self._last_force[which] = time.time()
            await refresh()

    async def get_dashboard(self, force: bool = False) -> dict:
        if force:
            await self._maybe_force("dashboard", self.refresh_dashboard)
        data = self._dash or {"unassigned": [], "fire_queue": [], "employees": [], "sla": [], "stale": []}
        return {"meta": self.meta(self._dash_at), **data}

    async def get_gaps(self, force: bool = False) -> dict:
        if force:
            await self._maybe_force("gaps", self.refresh_gaps)
        data = self._gaps or analysis.empty_gaps(now_utc())
        return {"meta": self.meta(self._gaps_at), **data}

    def health(self) -> dict:
        last = max(filter(None, [self._dash_at, self._gaps_at]), default=None)
        failing = {e["source"] for e in self._errors.values()}

        def src(name: str, configured: bool, kind: str = "api") -> dict:
            if kind == "link":
                return {"status": "link-only", "configured": configured, "error": None}
            msgs = [e["message"] for e in self._errors.values() if e["source"] == name]
            return {"status": "error" if name in failing else "ok",
                    "configured": configured or settings.mock, "error": msgs[0] if msgs else None}

        return {
            "status": "degraded" if self._errors else "ok",
            "mock_mode": settings.mock,
            **branding(),
            "last_sync": iso_z(datetime.fromtimestamp(last, timezone.utc)) if last else None,
            "uptime_seconds": int(time.time() - self.started_at),
            "sources": {
                "connectwise": src("ConnectWise", settings.cw_configured),
                "hudu": src("Hudu", settings.hudu_configured),
                "screenconnect": src("ScreenConnect", bool(settings.sc_host), kind="link"),
            },
        }


store = Store()
