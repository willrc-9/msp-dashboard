"""ConnectWise Manage REST client (v4_6_release/apis/3.0).

Auth: Basic `companyid+publickey:privatekey` plus a `clientId` header.
Both live and mock payloads go through `normalize_ticket`, so the rest of the
app only ever sees one ticket shape.
"""
from __future__ import annotations

import logging
from datetime import datetime

import httpx

from .. import mock_data
from ..config import settings
from ..timeutil import month_start_utc, now_utc, parse_iso, to_ms
from . import screenconnect

log = logging.getLogger(__name__)

API_PATH = "/v4_6_release/apis/3.0"
PAGE_SIZE = 250
MAX_PAGES = 20

# Only the fields we use; keeps responses small.
OPEN_FIELDS = ",".join([
    "id", "summary", "company/name", "priority/name", "status/name",
    "owner/identifier", "owner/name", "resources", "type/name", "subType/name", "item/name",
    "requiredDate", "deviceIdentifier", "dateEntered", "_info",
])
CLOSED_FIELDS = ",".join([
    "id", "summary", "company/name", "type/name", "subType/name", "item/name",
    "closedDate", "dateEntered",
])


class ConfigError(RuntimeError):
    """Raised when live mode is on but credentials are missing."""


def ticket_url(ticket_id: int | str) -> str:
    """Direct link that opens a ticket in the ConnectWise web UI."""
    host = settings.cw_host or "cw.example.com"
    return (f"https://{host}/v4_6_release/services/system_io/Service/"
            f"fv_sr100_request.rails?service_recid={ticket_id}")


def _name(obj: dict | None, key: str = "name") -> str:
    return ((obj or {}).get(key) or "").strip()


def normalize_ticket(raw: dict) -> dict:
    """Flatten a raw ConnectWise ticket into the shape the dashboard uses."""
    info = raw.get("_info") or {}
    owner = _name(raw.get("owner"), "identifier") or _name(raw.get("owner")) or None
    owner_name = _name(raw.get("owner")) or owner
    resources = (raw.get("resources") or "").strip()
    # "resources" is a comma-separated list of member identifiers; the first one
    # stands in as the ticket's owner when no owner is set.
    first_resource = resources.split(",")[0].strip() or None
    entered = parse_iso(raw.get("dateEntered") or info.get("dateEntered"))
    updated = parse_iso(info.get("lastUpdated")) or entered
    company = _name(raw.get("company"))
    device = (raw.get("deviceIdentifier") or "").strip() or None
    tid = raw["id"]
    return {
        "id": tid,
        "summary": (raw.get("summary") or "").strip(),
        "company": company,
        "priority": _name(raw.get("priority")),
        "status": _name(raw.get("status")),
        "owner": owner,
        "owner_name": owner_name,
        # Who the wallboard groups this ticket under (owner, else first resource).
        "assignee_id": owner or first_resource,
        "assignee_name": owner_name or first_resource,
        "tech": owner_name or resources or None,
        "unassigned": not owner and not resources,
        "entered_ms": to_ms(entered),
        "last_updated_ms": to_ms(updated),
        "closed_ms": to_ms(parse_iso(raw.get("closedDate"))),
        "type": _name(raw.get("type")),
        "sub_type": _name(raw.get("subType")),
        "item": _name(raw.get("item")),
        "device": device,
        "sla_due_ms": to_ms(parse_iso(raw.get("requiredDate"))),
        "url": ticket_url(tid),
        "screenconnect_url": screenconnect.build_launch_url(company, device),
    }


def _client() -> httpx.AsyncClient:
    if not settings.cw_configured:
        raise ConfigError(
            "ConnectWise isn't configured. Set CW_URL, CW_COMPANY_ID, CW_PUBLIC_KEY, "
            "CW_PRIVATE_KEY and CW_CLIENT_ID in .env, or set USE_MOCK_DATA=true."
        )
    return httpx.AsyncClient(
        base_url=f"https://{settings.cw_host}{API_PATH}",
        auth=httpx.BasicAuth(f"{settings.cw_company_id}+{settings.cw_public_key}",
                             settings.cw_private_key),
        headers={"clientId": settings.cw_client_id, "Accept": "application/json"},
        timeout=httpx.Timeout(25.0),
    )


async def _get_all(client: httpx.AsyncClient, path: str, params: dict) -> list[dict]:
    """Follow ConnectWise page-based pagination."""
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        resp = await client.get(path, params={**params, "page": page, "pageSize": PAGE_SIZE})
        resp.raise_for_status()
        batch = resp.json()
        items.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
    return items


async def fetch_open_tickets() -> list[dict]:
    """All open service tickets (unassigned, SLA and stale panels filter from these)."""
    if settings.mock:
        raw = mock_data.raw_open_tickets()
    else:
        async with _client() as client:
            raw = await _get_all(client, "/service/tickets", {
                "conditions": "closedFlag=false",
                "fields": OPEN_FIELDS,
                "orderBy": "id desc",
            })
    return [normalize_ticket(r) for r in raw]


async def fetch_closed_this_month(now: datetime | None = None) -> list[dict]:
    """Tickets closed since the first of the current month, incl. type/subType/item."""
    now = now or now_utc()
    if settings.mock:
        raw = mock_data.raw_closed_tickets()
    else:
        start = month_start_utc(now).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with _client() as client:
            raw = await _get_all(client, "/service/tickets", {
                "conditions": f"closedFlag=true and closedDate >= [{start}]",
                "fields": CLOSED_FIELDS,
                "orderBy": "id desc",
            })
    return [normalize_ticket(r) for r in raw]
