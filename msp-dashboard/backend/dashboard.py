"""Turns normalised open tickets into the wallboard panels.

Panels: the unassigned ("fire") queue, one column per employee with the tickets
assigned to them, the high-priority SLA countdown and the stale-ticket strip.

Timestamps are returned as epoch milliseconds; the browser computes live ages
and countdowns from them so the numbers tick every second between refreshes.
"""
from __future__ import annotations

from .config import settings

SLA_LIST_LIMIT = 12


def _card(t: dict) -> dict:
    return {
        "id": t["id"],
        "summary": t["summary"],
        "company": t["company"],
        "priority": t["priority"],
        "status": t["status"],
        "tech": t["tech"],
        "owner_name": t.get("assignee_name"),
        "entered_ms": t["entered_ms"],
        "last_updated_ms": t["last_updated_ms"],
        "url": t["url"],
        "screenconnect_url": t["screenconnect_url"],
    }


def _sla_due(t: dict) -> tuple[int | None, str | None]:
    """Due time from ConnectWise's required date, else an estimate from the priority."""
    if t["sla_due_ms"]:
        return t["sla_due_ms"], "required"
    minutes = settings.sla_fallback_minutes.get(t["priority"].lower())
    if minutes and t["entered_ms"]:
        return t["entered_ms"] + minutes * 60_000, "estimated"
    return None, None


def _priority_rank(name: str) -> int:
    """0 critical, 1 high, 2 medium/unknown, 3 low (for sorting cards in a column)."""
    n = (name or "").lower()
    if "critical" in n or "urgent" in n or "priority 1" in n:
        return 0
    if "high" in n or "priority 2" in n:
        return 1
    if "low" in n or "priority 4" in n or "priority 5" in n:
        return 3
    return 2


def _group_by_employee(tickets: list[dict]) -> list[dict]:
    """One entry per assigned employee: name, open-ticket count and their tickets.

    Columns are sorted by name so they don't jump around on the TV between
    refreshes; inside a column, the most urgent and oldest tickets come first.
    """
    groups: dict[str, dict] = {}
    for t in tickets:
        if t["unassigned"] or not t.get("assignee_id"):
            continue
        key = t["assignee_id"].lower()
        g = groups.setdefault(key, {
            "owner_id": t["assignee_id"],
            "owner_name": t.get("assignee_name") or t["assignee_id"],
            "tickets": [],
        })
        # A resource-only ticket only knows the identifier; prefer a real name.
        name = t.get("assignee_name")
        if name and g["owner_name"] == g["owner_id"]:
            g["owner_name"] = name
        g["tickets"].append(t)

    out = []
    for g in groups.values():
        g["tickets"].sort(key=lambda t: (_priority_rank(t["priority"]), t["entered_ms"] or 0))
        out.append({
            "owner_id": g["owner_id"],
            "owner_name": g["owner_name"],
            "ticket_count": len(g["tickets"]),
            "critical_count": sum(1 for t in g["tickets"] if _priority_rank(t["priority"]) == 0),
            "tickets": [_card(t) for t in g["tickets"]],
        })
    out.sort(key=lambda g: g["owner_name"].lower())
    return out


def build_dashboard(tickets: list[dict], now_ms: int) -> dict:
    # Panel A: open tickets with no owner and no resources, oldest first.
    fire = sorted((t for t in tickets if t["unassigned"]), key=lambda t: t["entered_ms"] or 0)

    # Panel B: High/Urgent/Critical tickets due within the window (or already breached).
    high = {p.lower() for p in settings.high_priorities}
    horizon = now_ms + settings.sla_window_hours * 3_600_000
    sla = []
    for t in tickets:
        if t["priority"].lower() not in high:
            continue
        due, source = _sla_due(t)
        if due is None or due > horizon:
            continue
        sla.append({**_card(t), "sla_due_ms": due, "sla_source": source})
    sla.sort(key=lambda t: t["sla_due_ms"])

    # Panel C: waiting on the customer with no update for STALE_DAYS or more.
    stale_status = {s.lower() for s in settings.stale_statuses}
    cutoff = now_ms - settings.stale_days * 86_400_000
    stale = sorted(
        (t for t in tickets
         if t["status"].lower() in stale_status
         and t["last_updated_ms"] and t["last_updated_ms"] <= cutoff),
        key=lambda t: t["last_updated_ms"],
    )

    unassigned = [_card(t) for t in fire]
    return {
        # "unassigned" is the name the employee board uses; "fire_queue" is kept
        # (same list) so anything built against the earlier response still works.
        "unassigned": unassigned,
        "fire_queue": unassigned,
        "employees": _group_by_employee(tickets),
        "sla": sla[:SLA_LIST_LIMIT],
        "stale": [_card(t) for t in stale],
    }
