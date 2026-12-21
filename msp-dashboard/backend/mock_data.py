"""Realistic sample data for demo / test mode (USE_MOCK_DATA=true).

The functions return payloads shaped like the real ConnectWise and Hudu API
responses, so they pass through the same normalisers as live data. Open tickets
are anchored to the moment the server started and spread across a four-person
team (see TEAM). The unassigned tickets begin at 2, 5, 12 and 22 minutes old and keep ageing in real time, so you can watch the
yellow and red thresholds trigger during a demo.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .timeutil import iso_z, month_start_utc, now_utc

_STARTED = now_utc()

MOCK_HUDU_BASE = "https://hudu.example.local"

# A small MSP service team: two helpdesk techs, an escalation engineer and the
# service manager (identifier -> display name, as ConnectWise returns them).
TEAM = {
    "jsmith": "Jordan Smith",    # Helpdesk
    "mlee": "Morgan Lee",        # Helpdesk
    "kpatel": "Kiran Patel",     # Escalation engineer
    "arivera": "Alex Rivera",    # Service manager
}

COMPANIES = [
    "Riverside Dental Group", "Northwind Legal LLP", "Summit Accounting",
    "Pinecrest Realty", "Cedar Ridge Veterinary", "Harbor Logistics",
    "Brightway Pediatrics", "Ironclad Construction", "Maple & Finch Architects",
]


def _ago(**kw) -> str:
    return iso_z(_STARTED - timedelta(**kw))


def _ahead(**kw) -> str:
    return iso_z(_STARTED + timedelta(**kw))


def _ticket(tid, summary, company, priority, status, *, owner=None, entered, updated=None,
            type_=None, sub=None, item=None, due=None, device=None, resources=None):
    t = {
        "id": tid,
        "summary": summary,
        "company": {"name": company},
        "priority": {"name": priority},
        "status": {"name": status},
        "dateEntered": entered,
        "_info": {"lastUpdated": updated or entered},
    }
    if owner:
        t["owner"] = {"identifier": owner, "name": TEAM.get(owner, owner)}
    if resources:
        t["resources"] = resources
    if type_:
        t["type"] = {"name": type_}
    if sub:
        t["subType"] = {"name": sub}
    if item:
        t["item"] = {"name": item}
    if due:
        t["requiredDate"] = due
    if device:
        t["deviceIdentifier"] = device
    return t


def raw_open_tickets() -> list[dict]:
    """Open service tickets in the shape of GET /service/tickets."""
    return [
        # ---- Unassigned fires: 22m (critical), 12m (warning), 5m, 2m ----------
        _ticket(48211, "Server unreachable: RDP and file shares down", COMPANIES[0],
                "Priority 1 - Critical", "New", entered=_ago(minutes=22),
                type_="Server", sub="Server Down", device="RVD-SRV01", due=_ahead(minutes=38)),
        _ticket(48214, "Cannot print to 3rd floor copier", COMPANIES[1],
                "Priority 3 - Medium", "New", entered=_ago(minutes=12),
                type_="Printing", sub="Printer Offline"),
        _ticket(48217, "New hire laptop will not join the domain", COMPANIES[2],
                "Priority 3 - Medium", "New", entered=_ago(minutes=5),
                type_="Account", sub="Domain Join", device="SUM-LT-0142"),
        _ticket(48219, "Outlook keeps asking for password after reset", COMPANIES[3],
                "Priority 3 - Medium", "New", entered=_ago(minutes=2),
                type_="Email", sub="Outlook Profile Corruption"),

        # ---- High priority with SLA targets (assigned) -------------------------
        _ticket(48172, "Firewall HA pair failed over, branch VPN down", COMPANIES[5],
                "Priority 1 - Critical", "In Progress", owner="jsmith",
                entered=_ago(hours=3), updated=_ago(minutes=9),
                type_="Network", sub="VPN Connectivity", device="HLG-FW02", due=_ago(minutes=12)),
        _ticket(48190, "Exchange mail queue backing up, external mail delayed", COMPANIES[4],
                "Priority 2 - High", "In Progress", owner="mlee",
                entered=_ago(hours=2), updated=_ago(minutes=20),
                type_="Email", sub="Mail Flow", due=_ahead(minutes=18)),
        _ticket(48203, "Ransomware indicators on file server, host isolated", COMPANIES[6],
                "Priority 1 - Critical", "In Progress", owner="kpatel",
                entered=_ago(hours=1, minutes=10), updated=_ago(minutes=4),
                type_="Security", sub="Malware", device="BWP-FS01", due=_ahead(minutes=47)),
        _ticket(48195, "Phone system one-way audio on inbound calls", COMPANIES[7],
                "Urgent", "In Progress", owner="mlee",
                entered=_ago(hours=1), updated=_ago(minutes=30),
                type_="Telephony", sub="Audio Quality"),  # no required date: SLA is estimated
        _ticket(48160, "Wi-Fi outage at branch office", COMPANIES[8],
                "Priority 2 - High", "Scheduled", owner="jsmith",
                entered=_ago(hours=5), updated=_ago(hours=1),
                type_="Network", sub="Wi-Fi Drops", due=_ahead(hours=2, minutes=10)),
        _ticket(48155, "Intermittent ERP slowness for the AP team", COMPANIES[5],
                "Priority 2 - High", "In Progress", owner="kpatel",
                entered=_ago(hours=6), updated=_ago(hours=2),
                type_="Software", sub="Line of Business App", due=_ahead(hours=5)),

        # ---- Waiting on customer: three 3+ days stale, one fresh ---------------
        _ticket(47890, "Awaiting MFA approval from user to finish setup", COMPANIES[4],
                "Priority 3 - Medium", "Waiting on Customer", owner="mlee",
                entered=_ago(days=6), updated=_ago(days=4, hours=3),
                type_="Microsoft 365", sub="MFA Enrollment"),
        _ticket(47822, "Need credentials for the new vendor portal", COMPANIES[1],
                "Priority 3 - Medium", "Waiting on Customer", owner="kpatel",
                entered=_ago(days=9), updated=_ago(days=5, hours=1),
                type_="Account", sub="Access Request"),
        _ticket(47905, "Pending signed quote for firewall refresh", COMPANIES[7],
                "Priority 4 - Low", "Waiting on Customer", owner="jsmith",
                entered=_ago(days=8), updated=_ago(days=3, hours=2),
                type_="Project", sub="Quote"),
        _ticket(47760, "Customer to confirm maintenance window", COMPANIES[2],
                "Priority 4 - Low", "Pending Client", owner="mlee",
                entered=_ago(days=10), updated=_ago(days=6, hours=6),
                type_="Network", sub="Maintenance"),
        _ticket(48120, "Waiting for user to restart and retest laptop", COMPANIES[3],
                "Priority 3 - Medium", "Waiting on Customer", owner="kpatel",
                entered=_ago(days=2), updated=_ago(days=1, hours=2),
                type_="Hardware", sub="Laptop Slow"),

        # ---- Ordinary in-flight work -------------------------------------------
        _ticket(48201, "Add shared mailbox for front desk", COMPANIES[0], "Priority 4 - Low",
                "In Progress", owner="jsmith", entered=_ago(hours=4), updated=_ago(hours=1),
                type_="Email", sub="Shared Mailbox"),
        _ticket(48198, "Monitor flickering on reception PC", COMPANIES[6], "Priority 4 - Low",
                "Scheduled", owner="mlee", entered=_ago(hours=7), updated=_ago(hours=3),
                type_="Hardware", sub="Monitor"),
        _ticket(48186, "Quarterly patch review", COMPANIES[5], "Priority 4 - Low",
                "In Progress", owner="kpatel", entered=_ago(days=1), updated=_ago(hours=5),
                type_="Maintenance", sub="Patching"),
        _ticket(48208, "Reset MFA for returning employee", COMPANIES[4], "Priority 3 - Medium",
                "New", owner="jsmith", entered=_ago(minutes=35), updated=_ago(minutes=30),
                type_="Microsoft 365", sub="MFA Enrollment"),
        _ticket(48206, "Scanner not sending to email", COMPANIES[8], "Priority 3 - Medium",
                "In Progress", owner="mlee", entered=_ago(minutes=50), updated=_ago(minutes=15),
                type_="Printing", sub="Scan to Email"),
        # Resource-only assignment (no owner set): still lands in Morgan's column.
        _ticket(48204, "Teams calls dropping for sales team", COMPANIES[3], "Priority 3 - Medium",
                "In Progress", resources="mlee", entered=_ago(hours=1, minutes=40),
                updated=_ago(minutes=25), type_="Microsoft 365", sub="Teams"),

        # ---- Escalations and account work owned by the service manager ---------
        _ticket(48176, "Repeated phishing reports, review mail filtering policy", COMPANIES[1],
                "Priority 2 - High", "In Progress", owner="arivera",
                entered=_ago(hours=3, minutes=30), updated=_ago(minutes=40),
                type_="Security", sub="Phishing", due=_ahead(hours=1, minutes=20)),
        _ticket(48140, "Plan server migration cutover with client", COMPANIES[0],
                "Priority 3 - Medium", "Scheduled", owner="arivera",
                entered=_ago(days=2), updated=_ago(hours=6),
                type_="Project", sub="Migration"),
        _ticket(48112, "Quarterly business review prep", COMPANIES[6], "Priority 4 - Low",
                "In Progress", owner="arivera", entered=_ago(days=3), updated=_ago(hours=20),
                type_="Account Management", sub="QBR"),
    ]


# (type, subType, item, ticket summaries, count this month)
_CLOSED_CATEGORIES = [
    ("Email", "Outlook Profile Corruption", "Outlook",
     ["Outlook will not open, profile error", "Outlook stuck on loading profile",
      "Outlook keeps asking for password", "Rebuild Outlook profile"], 7),
    ("Network", "VPN Connectivity", "VPN Client",
     ["VPN will not connect from home", "VPN drops every few minutes",
      "Cannot reach file server over VPN"], 6),
    ("Account", "Password Reset", "Active Directory",
     ["Password reset request", "User locked out of account", "Expired password at login"], 9),
    ("Microsoft 365", "MFA Enrollment", "Authenticator",
     ["New phone, need MFA moved", "MFA enrollment for new hire", "MFA prompt not arriving"], 5),
    ("Printing", "Printer Offline", "Printer",
     ["Printer shows offline", "Cannot print to front desk printer"], 5),
    ("Hardware", "Docking Station Not Detected", "Dock",
     ["Dock not detected after update", "External monitors blank on dock"], 4),
    ("Software", "QuickBooks Update Error", "QuickBooks",
     ["QuickBooks update fails with error", "QuickBooks will not open after update"], 4),
    ("Backup", "Failed Backup Alert", "Backup Agent",
     ["Failed backup alert on file server", "Backup job failed overnight"], 4),
    ("Network", "Wi-Fi Drops", "Access Point",
     ["Wi-Fi keeps dropping in conference room", "Wi-Fi drops on second floor"], 3),
]

# Tickets with no Type/SubType: the finder groups these by summary keyword.
_UNTYPED_SUMMARIES = [
    "Scan to folder failing on the copier",
    "Scan to folder not working for accounting",
    "Scan to folder error after password change",
]


def raw_closed_tickets() -> list[dict]:
    """Closed tickets for the current calendar month (40+), GET /service/tickets shape."""
    rng = random.Random(42)
    now = now_utc()
    month_start = month_start_utc(now)
    window = max((now - timedelta(hours=1) - month_start).total_seconds(), 3600)
    tid = 46000
    out: list[dict] = []

    def closed_at() -> datetime:
        return month_start + timedelta(seconds=rng.uniform(0, window))

    for type_, sub, item, summaries, count in _CLOSED_CATEGORIES:
        for i in range(count):
            tid += 1
            closed = closed_at()
            t = _ticket(tid, summaries[i % len(summaries)], rng.choice(COMPANIES),
                        "Priority 3 - Medium", "Closed", owner=rng.choice(list(TEAM)),
                        entered=iso_z(closed - timedelta(hours=rng.randint(1, 30))),
                        type_=type_, sub=sub, item=item)
            t["closedDate"] = iso_z(closed)
            t["_info"]["lastUpdated"] = iso_z(closed)
            out.append(t)

    for summary in _UNTYPED_SUMMARIES:
        tid += 1
        closed = closed_at()
        t = _ticket(tid, summary, rng.choice(COMPANIES), "Priority 4 - Low", "Closed",
                    owner=rng.choice(list(TEAM)),
                    entered=iso_z(closed - timedelta(hours=rng.randint(1, 20))))
        t["closedDate"] = iso_z(closed)
        out.append(t)
    return out


def _article(aid, name, slug, days_old, content, company_id=None):
    updated = iso_z(now_utc() - timedelta(days=days_old))
    return {
        "id": aid,
        "name": name,
        "slug": slug,
        "company_id": company_id,
        "updated_at": updated,
        "url": f"{MOCK_HUDU_BASE}/a/{slug}",
        "content": content,
    }


def raw_hudu_articles() -> dict:
    """Hudu KB articles in the shape of GET /api/v1/articles: matching, outdated and missing."""
    return {"articles": [
        _article(1, "Password Reset Procedure (Active Directory and M365)", "password-reset",
                 60, "<p>Steps to reset a password and unlock an account.</p>"),
        _article(2, "Printer Offline Troubleshooting Checklist", "printer-offline",
                 120, "<p>Check spooler, port, drivers and network path.</p>"),
        _article(3, "Fixing Outlook Profile Corruption", "outlook-profile",
                 505, "<p>Create a new Outlook profile and re-add the mailbox.</p>"),
        _article(4, "MFA Enrollment and Authenticator Reset Guide", "mfa-enrollment",
                 430, "<p>Move the authenticator to a new phone and re-register.</p>"),
        _article(5, "Wi-Fi Drops: Access Point Checks", "wifi-drops",
                 90, "<p>Channel plan, firmware and roaming settings.</p>"),
        _article(6, "Backup Failure Triage (Veeam and Datto)", "backup-triage", 380,
                 "<p>How to handle a Failed Backup Alert: check repository, credentials and VSS.</p>"),
        # Decoys that should not match a ticket category:
        _article(7, "VPN Policy and Acceptable Use", "vpn-policy", 200,
                 "<p>Who may use the VPN and what is allowed.</p>"),
        _article(8, "New Hire Onboarding Checklist", "new-hire-checklist", 30,
                 "<p>Accounts, hardware and welcome email.</p>"),
        _article(9, "Office Network Diagram Template", "network-diagram", 150,
                 "<p>Visio template for site diagrams.</p>", company_id=12),
        _article(10, "Phone System Quick Reference", "phone-quick-ref", 75,
                 "<p>Extensions and voicemail setup.</p>"),
    ]}
