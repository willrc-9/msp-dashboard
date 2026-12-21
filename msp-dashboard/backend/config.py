"""Settings loaded from environment variables / .env."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def _str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in _str(name, default).split(",") if x.strip()]


def _json(name: str, default: dict) -> dict:
    raw = _str(name, "")
    if not raw:
        return default
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else default
    except json.JSONDecodeError:
        return default


def _host(value: str) -> str:
    """Strip scheme and trailing slash so users can paste either form."""
    value = value.strip()
    for prefix in ("https://", "http://"):
        if value.lower().startswith(prefix):
            value = value[len(prefix):]
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    mock: bool
    host: str
    port: int
    timezone: str

    company_name: str
    company_logo_url: str

    refresh_seconds: int
    knowledge_refresh_seconds: int
    hudu_cache_seconds: int

    cw_host: str
    cw_company_id: str
    cw_public_key: str
    cw_private_key: str
    cw_client_id: str
    stale_statuses: list[str]
    stale_days: int
    high_priorities: list[str]
    sla_window_hours: int
    sla_fallback_minutes: dict[str, int]
    fire_warn_minutes: int
    fire_crit_minutes: int
    sla_warn_minutes: int

    sc_host: str
    sc_template: str
    sc_company_map: dict[str, str]

    hudu_url: str
    hudu_api_key: str
    hudu_kb_url: str
    outdated_days: int
    gap_top_n: int

    @property
    def cw_configured(self) -> bool:
        return all([self.cw_host, self.cw_company_id, self.cw_public_key,
                    self.cw_private_key, self.cw_client_id])

    @property
    def hudu_configured(self) -> bool:
        return bool(self.hudu_url and self.hudu_api_key)


def load() -> Settings:
    hudu_url = _str("HUDU_URL").rstrip("/")
    fallback = _json("SLA_FALLBACK_MINUTES", {})
    return Settings(
        mock=_bool("USE_MOCK_DATA", True),
        host=_str("HOST", "0.0.0.0"),
        port=_int("PORT", 8000),
        timezone=_str("TIMEZONE", "UTC"),
        company_name=_str("COMPANY_NAME"),
        company_logo_url=_str("COMPANY_LOGO_URL"),
        refresh_seconds=max(10, _int("REFRESH_SECONDS", 60)),
        knowledge_refresh_seconds=max(30, _int("KNOWLEDGE_REFRESH_SECONDS", 300)),
        hudu_cache_seconds=max(30, _int("HUDU_CACHE_SECONDS", 900)),
        cw_host=_host(_str("CW_URL")),
        cw_company_id=_str("CW_COMPANY_ID"),
        cw_public_key=_str("CW_PUBLIC_KEY"),
        cw_private_key=_str("CW_PRIVATE_KEY"),
        cw_client_id=_str("CW_CLIENT_ID"),
        stale_statuses=_list("CW_STALE_STATUSES", "Waiting on Customer,Pending Client"),
        stale_days=_int("STALE_DAYS", 3),
        high_priorities=_list(
            "CW_HIGH_PRIORITIES",
            "Priority 1 - Critical,Priority 2 - High,Urgent,Critical,High",
        ),
        sla_window_hours=_int("SLA_WINDOW_HOURS", 8),
        sla_fallback_minutes={str(k).lower(): int(v) for k, v in fallback.items()},
        fire_warn_minutes=_int("FIRE_WARN_MINUTES", 10),
        fire_crit_minutes=_int("FIRE_CRIT_MINUTES", 15),
        sla_warn_minutes=_int("SLA_WARN_MINUTES", 30),
        sc_host=_host(_str("SC_URL")),
        sc_template=_str("SC_LAUNCH_TEMPLATE", "https://{SC_URL}/Host#Access///{search_term}"),
        sc_company_map=_json("SC_COMPANY_MAP", {}),
        hudu_url=hudu_url,
        hudu_api_key=_str("HUDU_API_KEY"),
        hudu_kb_url=_str("HUDU_KB_URL", f"{hudu_url}/kba" if hudu_url else "").rstrip("/"),
        outdated_days=_int("OUTDATED_DAYS", 365),
        gap_top_n=max(1, _int("GAP_TOP_N", 5)),
    )


settings = load()
