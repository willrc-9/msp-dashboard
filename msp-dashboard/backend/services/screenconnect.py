"""ScreenConnect deep-link generator (no API calls).

Builds a Host-page search URL from a device name (preferred) or the company name.
The URL shape is configurable with SC_LAUNCH_TEMPLATE in .env.
"""
from __future__ import annotations

from urllib.parse import quote

from ..config import settings

MOCK_HOST = "screenconnect.example.com"


def host() -> str:
    if settings.sc_host:
        return settings.sc_host
    return MOCK_HOST if settings.mock else ""


def search_term(company: str | None, device: str | None) -> str:
    """Device or asset tag wins; otherwise the mapped (or plain) company name."""
    if device and device.strip():
        return device.strip()
    if company and company.strip():
        name = company.strip()
        return str(settings.sc_company_map.get(name, name))
    return ""


def build_launch_url(company: str | None, device: str | None) -> str | None:
    h = host()
    term = search_term(company, device)
    if not h or not term:
        return None
    return (settings.sc_template
            .replace("{SC_URL}", h)
            .replace("{search_term}", quote(term, safe="")))
