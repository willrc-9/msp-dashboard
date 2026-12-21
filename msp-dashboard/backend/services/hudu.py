"""Hudu REST client: fetches KB articles (/api/v1/articles) with an x-api-key header."""
from __future__ import annotations

import html
import logging
import re
import time

import httpx

from .. import mock_data
from ..config import settings
from ..timeutil import parse_iso, to_ms

log = logging.getLogger(__name__)

PAGE_SIZE = 100
MAX_PAGES = 30
_TAG = re.compile(r"<[^>]+>")

_cache: dict = {"at": 0.0, "articles": None}


class ConfigError(RuntimeError):
    """Raised when live mode is on but Hudu credentials are missing."""


def base_url() -> str:
    return settings.hudu_url or (mock_data.MOCK_HUDU_BASE if settings.mock else "")


def kb_url() -> str:
    """Landing page for the Hudu knowledge base (used when no article matches)."""
    if settings.hudu_kb_url:
        return settings.hudu_kb_url
    return f"{base_url()}/kba" if base_url() else ""


def normalize_article(raw: dict) -> dict:
    slug = raw.get("slug") or ""
    content = html.unescape(_TAG.sub(" ", raw.get("content") or ""))
    return {
        "id": raw.get("id"),
        "title": (raw.get("name") or "").strip(),
        "company_id": raw.get("company_id"),
        "updated_ms": to_ms(parse_iso(raw.get("updated_at"))),
        "url": raw.get("url") or (f"{base_url()}/a/{slug}" if slug else kb_url()),
        "content": re.sub(r"\s+", " ", content).strip()[:4000],
    }


async def fetch_articles(force: bool = False) -> list[dict]:
    """Normalised KB articles, cached for HUDU_CACHE_SECONDS."""
    fresh = (time.time() - _cache["at"]) < settings.hudu_cache_seconds
    if _cache["articles"] is not None and fresh and not force:
        return _cache["articles"]

    if settings.mock:
        raw_items = mock_data.raw_hudu_articles()["articles"]
    else:
        if not settings.hudu_configured:
            raise ConfigError(
                "Hudu isn't configured. Set HUDU_URL and HUDU_API_KEY in .env, "
                "or set USE_MOCK_DATA=true."
            )
        raw_items = []
        async with httpx.AsyncClient(
            base_url=settings.hudu_url,
            headers={"x-api-key": settings.hudu_api_key, "Accept": "application/json"},
            timeout=httpx.Timeout(25.0),
        ) as client:
            for page in range(1, MAX_PAGES + 1):
                resp = await client.get("/api/v1/articles",
                                        params={"page": page, "page_size": PAGE_SIZE})
                resp.raise_for_status()
                data = resp.json()
                # Hudu returns either {"articles": [...]} or a bare list depending on version.
                batch = data.get("articles", []) if isinstance(data, dict) else data
                raw_items.extend(batch)
                if len(batch) < PAGE_SIZE:
                    break

    articles = [normalize_article(a) for a in raw_items]
    _cache.update(at=time.time(), articles=articles)
    return articles
