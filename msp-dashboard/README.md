# Zero-Friction Triage & Knowledge Gap Finder

A self-hosted MSP operations dashboard for a wall-mounted TV or second monitor.
FastAPI backend, plain HTML/CSS/JS frontend (no build step).

| Panel | What it shows |
|---|---|
| Unassigned ("Fire") column | First column of the TV Wallboard: open tickets with no owner and no resources. Live age counter, yellow at 10 min, red and pulsing at 15 min, ConnectWise deep link, **Launch ScreenConnect** button. |
| Employee columns | One column per employee (owner, or first resource if no owner is set) with a live open-ticket count and compact cards: ConnectWise link, company, summary, priority, status, time open and a ScreenConnect button. Most urgent, then oldest, first. Columns auto-fit 1080p and 1440p screens and wrap onto a second row for bigger teams. |
| High-priority SLA countdown | High/Urgent/Critical tickets due within 8 hours or already breached, most urgent first (`0h 18m left`, `BREACHED by 12m`). |
| Waiting on customer | Tickets in a stale status with no update for 3+ days, with the days waiting and the assigned tech. |
| Knowledge gaps | Closed tickets this month grouped by Type / SubType, checked against Hudu articles. Top 5 categories with **No Doc** or **Outdated** status. |

## Quick start (mock mode)

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>. `USE_MOCK_DATA=true` is the default, so no API keys are needed.
The mock queue starts with unassigned tickets at 2, 5, 12 and 22 minutes old and they keep ageing,
so you will see the yellow and red states appear while you watch.

Views (also reachable by URL hash, handy for a kiosk browser):

- `/#wallboard` is the default TV view.
- `/#gaps` is the Knowledge Gaps view.
- `/#split` shows both side by side. The Split tab appears on screens 2400 px wide or more (1440p ultrawide and up).

## Endpoints

| Endpoint | Returns |
|---|---|
| `GET /api/dashboard` | `unassigned` (also as `fire_queue`), `employees` (`owner_id`, `owner_name`, `ticket_count`, `critical_count`, `tickets`), `sla`, `stale`, and `meta` (mode, server time, last sync, errors, thresholds, `company_name`, `company_logo_url`) |
| `GET /api/knowledge-gaps` | `leaderboard` (Top N), `all_categories`, monthly `stats`, `meta` |
| `GET /api/health` | `status`, `mock_mode`, `company_name`, `company_logo_url`, `last_sync`, per-source status |

## Company name and logo (optional)

- `COMPANY_NAME=Acme IT` shows your name in the header next to the dashboard title.
- `COMPANY_LOGO_URL=https://...` (or a path such as `/static/brand.png`) shows that image in the header.
- Or leave `COMPANY_LOGO_URL` blank and drop a file at `static/logo.svg`, `static/logo.png` or `static/logo.webp`. It is picked up on the next refresh, no restart needed.
- With no logo, or one that fails to load, the header shows the title text only, never a broken image icon. The logo is capped at 36 px tall.

Add `?force=true` to the first two to refresh from the source APIs immediately (this is what the
**Refresh Now** button does; it is rate-limited to once per 10 seconds).
Interactive API docs are at `/docs`.

## Switching to live data

1. **ConnectWise Manage.** In ConnectWise, create an API member (System > Members > API Members) and generate a public and private key. Give its security role read access to Service Desk tickets. Register for a `clientId` at <https://developer.connectwise.com>. Then set:
   ```
   USE_MOCK_DATA=false
   CW_URL=na.myconnectwise.net        # host only
   CW_COMPANY_ID=yourcompanyid
   CW_PUBLIC_KEY=...
   CW_PRIVATE_KEY=...
   CW_CLIENT_ID=...
   ```
   Requests use Basic auth as `companyid+publickey:privatekey` plus the `clientId` header against `/v4_6_release/apis/3.0`.
2. **Match your names.** These must match ConnectWise exactly (case-insensitive):
   - `CW_STALE_STATUSES` is your "waiting on the customer" status names.
   - `CW_HIGH_PRIORITIES` is your High/Urgent/Critical priority names.
3. **Hudu.** Create an API key in Hudu (Admin > API Keys), then set `HUDU_URL=https://docs.yourmsp.com` and `HUDU_API_KEY=...`.
4. **ScreenConnect.** Set `SC_URL=remote.yourmsp.com`. The button opens `SC_LAUNCH_TEMPLATE` with `{search_term}` filled in from the ticket's device identifier, or the company name if there is no device. Use `SC_COMPANY_MAP='{"Riverside Dental": "RVD"}'` when your ScreenConnect group or session names differ from ConnectWise company names. If your instance uses a different URL shape, edit the template, for example `https://{SC_URL}/Host#Access/All%20Machines//{search_term}`.
5. Restart the server. If a source fails, the affected panels keep showing the last good data, the header pill turns yellow, and a banner explains what to fix. `/api/health` shows the same detail.

## How the numbers are decided

- **Unassigned** means no `owner` and an empty `resources` field.
- **SLA time** uses the ticket's ConnectWise *required date*. If a ticket has none, the dashboard estimates it as date entered plus `SLA_FALLBACK_MINUTES` for that priority, and labels it "Estimated target".
- **Stale** means the status is in `CW_STALE_STATUSES` and `_info.lastUpdated` is at least `STALE_DAYS` old.
- **Current month** starts at midnight on the 1st in `TIMEZONE` (default UTC).
- **Knowledge gaps.** Tickets are grouped by `Type / SubType`. Tickets with neither are grouped by their most common summary keyword (shown as `Untyped: keyword`). A category matches a Hudu article when most of its SubType words appear in the article title, or nearly all appear in the body and the title shares the Type word. A matching article older than `OUTDATED_DAYS` (365) is **Outdated**; no match is **No Doc**. Matching is word-based, so it is a good first pass rather than a guarantee. Check the "Open article" link before deciding.

## Project layout

```
backend/
  main.py            FastAPI app and endpoints
  store.py           in-memory cache + background polling, stale-on-error
  dashboard.py       builds the unassigned / SLA / stale panels
  analysis.py        knowledge gap grouping and matching
  mock_data.py       sample ConnectWise and Hudu payloads
  config.py          .env settings
  services/
    connectwise.py   Manage REST client, ticket normaliser, deep links
    hudu.py          KB article client with cache
    screenconnect.py launch-link builder
static/              index.html, styles.css, app.js
```

## Running it on a TV

- Open the URL in a browser in fullscreen or kiosk mode, for example `chromium --kiosk http://server:8000/#wallboard`.
- The browser polls every `REFRESH_SECONDS` (60). The backend serves a cache, so many screens do not add API load: ConnectWise is called once per refresh no matter how many browsers are open.
- To keep it running across reboots, run uvicorn under systemd, NSSM or Docker. There is no authentication, so keep it on your internal network or put it behind a reverse proxy.

## Status of live integrations

The ConnectWise and Hudu clients follow the documented REST APIs, but they have only been exercised against the built-in mock data, not a live tenant. If a call returns an unexpected shape, the dashboard shows the HTTP status or error in the banner rather than failing silently. Common first fixes are priority/status names, the `clientId`, and API member permissions.
