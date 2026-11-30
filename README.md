# Walmart Supercenter #2154 — Gemini Enterprise Field Manager Daily Brief Demo

End-to-end **Gemini Enterprise** executive demo for **Walmart Supercenter #2154** (Rogers, AR • Market 12), combining **PRD 2001 ("Field Manager Daily Brief — Squiggly")** executive-assistant intelligence with a hybrid local-first + Google BigQuery **FastMCP** server (`walmart-store-ops-mcp`), **One Walmart** SOP governance, **MyWalmart** task delegation, **AMP** & **Microsoft Teams** channels, **Calendar & External Signals**, **Customer Feedback**, **Gmail / Microsoft Outlook** field memos, **Memories**, reusable **Skills**, and autonomous **Schedules**.

---

## 1. Executive Use Case (PRD 2001 Field Manager Daily Brief)

**Persona:** **Rachel Lin**, Store Manager — Rogers Supercenter **#2154** (with role-scoped manager profiles for Coaches **Marcus Vance**, **Devon Brooks**, **Keisha Grant**, and **Asha Reynolds**) preparing for a 2:00 PM Market 12 Walk with Market Director **Grant Holloway**.

Instead of stitching together operational reports, AMP communications, calendars, weather, customer surveys, MyWalmart tasks, Teams, and email each morning, Rachel starts her day with a proactive executive assistant in **Gemini Enterprise**:

1. **Act 1 — Overnight Daily Brief & Day-over-Day Synthesis (`0:45–2:15`):**
   - Anchors to Rachel's overnight snapshot (`get_manager_daily_brief_context`) and learned preferences while preserving `MANDATORY_CORPORATE` AMP compliance notices (`AMP-2026-W47-01`, `AMP-2026-W47-02`).
   - Synthesizes overnight Coach handoffs (`TRK-RDC-4410` paused at Door 3, `TRK-TDC-8841` at Door 6), inbox memos, 21°F hard-freeze weather/competitor tire-stockout signals, calendar events, customer survey verbatims, and **prior-day deltas + WTD sales pacing** across all **10 departments**.
   - Ranks the top priorities with supporting evidence, transparent AI reasoning, and advisory next steps in an adaptive Walmart-branded HTML brief (or concise digest/table on request).
2. **Act 2 — Conversational Exploration, Dept 10 Deep Dive & Actioning (`2:15–3:45`):**
   - Investigates the Auto Care Center (`DEPT-10`) bay wait spike (`118 min`, `+77 min` DoD), `265/70R17` tire shortfall (`8` on hand vs. `24` booked, `36` arriving on `TRK-TDC-8841`), **Jordan Ellis**'s call-out, and cross-trained TIA tech **Derek Holloway** (`DEPT-09`).
   - Verifies governing **One Walmart** SOPs (`OW-SOP-ACC-104`, `OW-POL-ACC-208`, `OW-SOP-ACC-312`, `OW-SOP-LOG-115`), delegates/updates a MyWalmart task (`assign_or_update_mywalmart_task`), coordinates ACC Coach & Receiving on **Microsoft Teams** (`send_teams_chat`), and drafts a copy-ready plain-text escalation email to **Ozark Lift** (`#HYD-44892`) and Market 12 Facilities.
3. **Act 3 — Progressive Personalization, End-of-Day Handoff & Autonomous Schedules (`3:45–5:00`):**
   - Captures Rachel's conversational brief preference update (`save_manager_preference`) for future mornings without manual settings screens.
   - Reconciles `HISTORICAL` vs. `OPEN_BACKLOG` MyWalmart tasks, logs a `CLOSING -> OVERNIGHT` **Shift Handoff Note** (`log_shift_handoff_note`), and showcases the **5:00 AM Overnight Daily Brief Schedule** (`0 5 * * *` CT).

---

## 2. System Architecture

```mermaid
flowchart LR
    SM["Field Manager (Rachel Lin / Coaches)"] --> GE["Gemini Enterprise Workspace"]

    subgraph Gov["Adaptive Context, Governance & Autonomy"]
      MEM["Memories (15 Tools, Formulas & SLA Hurdles)"]
      SK1["Skill: walmart-store-manager-brief"]
      SK2["Skill: walmart-brand-design"]
      SCH["Schedules (5:00 AM Overnight Brief / 8:30 PM Close)"]
    end
    Gov --- GE

    GE <-->|"MCP SSE / Streamable HTTP"| MCP["walmart-store-ops-mcp (FastMCP ASGI • 15 Tools)"]
    GE <-->|"Inbox Search & Plain-Text Drafts"| MAIL["Gmail / Microsoft Outlook (6 Field .eml Memos)"]

    MCP <-->|"Parameterized SQL (@param / ?)"| BQ["Google BigQuery: walmart_store_ops_2154 (16 Tables / SQLite Mirror)"]
    BQ --- T1["Dept Performance + DoD/WTD, Pulse & Schedules"]
    BQ --- T2["SKUs, Substitute Graph & Inbound Dock Manifests"]
    BQ --- T3["One Walmart SOPs, MyWalmart Tasks & Shift Handoffs"]
    BQ --- T4["AMP, Teams, Calendar, External Signals, Feedback & Profiles"]
```

---

## 3. MCP Tool Roster (15 Tools) & BigQuery Warehouse (16 Tables)

Every tool returns **raw unaggregated operational records** plus `bigquery_metadata` (`warehouse`, `project_id`, `dataset`, `execution_mode`, `bq_job_id`, `referenced_tables`) so Gemini Enterprise dynamically selects the right signals and computes all variance, DoD, WTD, and feedback math itself.

### 11 Read-Only Retrieval Tools (`readOnlyHint=True`)

| Tool Name | Purpose & Raw Fields Returned |
| :--- | :--- |
| `get_manager_daily_brief_context` | Manager role, owned divisions/depts, overnight snapshot ID/cutoff timestamps, personalization maturity, and learned brief preferences. |
| `get_department_performance` | Raw sales, plan, COGS, labor, CVP markdowns, OSCA, OPD FTPR/wait, ACC bay wait, `prior_day_*` DoD baselines, WTD pacing, and hourly pulse. |
| `get_associate_schedules` | Shift rosters, attendance (`CLOCKED_IN`, `CALLED_OUT`, `LATE_ARRIVAL`), WTD hours, job titles, and certifications (`TIA_CERTIFIED_TECH`, `FORKLIFT_PLE`). |
| `search_skus` | SKU catalog, shelf/bin locations, `on_hand_qty`, `reserved_appointment_qty`, `in_transit_qty`, pricing, and directional substitute edges. |
| `get_inbound_truck_manifests` | RDC, HVDC, FDD, Tire DC, and hazmat trailers, dock doors, seal/unload statuses, ETAs, and pallet/SKU manifest lines. |
| `get_mywalmart_tasks` | `OPEN_BACKLOG` and `HISTORICAL` MyWalmart tasks across safety, compliance, pinpoint, freight, and seasonal execution. |
| `get_shift_handoff_notes` | Coach and Store Manager handoff logs across `OVERNIGHT`, `OPENING`, `MID_DAY`, and `CLOSING` shifts with unresolved task links. |
| `get_communications_and_amp` | `MANDATORY_CORPORATE` and `ROLE_RELEVANT` AMP bulletins plus recent Store #2154 Microsoft Teams channel messages. |
| `get_calendar_and_external_signals` | Store calendar events (huddles, compliance cutoffs, vendor windows, Market Walks) and weather, traffic, competitor, and local event signals. |
| `get_customer_feedback` | Post-visit ACC, OPD 5-Star App, and receipt survey ratings, sentiment, topic tags, verbatims, and resolution statuses. |
| `search_one_walmart_kb` | Authoritative **One Walmart** Policies & SOPs (`OW-SOP-ACC-104`, `OW-POL-ACC-208`, `OW-SOP-ACC-312`, labor flexing, OPD, and dock SOPs). |

### 4 Advisory Action & Personalization Tools (`readOnlyHint=False`)

| Tool Name | Purpose & Operational Side Effect |
| :--- | :--- |
| `save_manager_preference` | Persists explicit or conversationally learned Daily Brief layout, detail level, priority focus topics, and notes in `dim_manager_profiles`. |
| `assign_or_update_mywalmart_task` | Creates, assigns/reassigns, or updates status, priority, and notes on a **MyWalmart** task in `fact_mywalmart_tasks`. |
| `send_teams_chat` | Dispatches operational coordination messages to Store #2154 Microsoft Teams channels/Coaches and logs delivery receipts. |
| `log_shift_handoff_note` | Persists structured shift-to-shift handoff entries (`from_shift`, `to_shift`, `priority_level`, `unresolved_task_ids`) in `fact_shift_handoff_notes`. |

### 16 Google BigQuery / SQLite Tables (`walmart_store_ops_2154`)

1. `fact_department_performance` — Daily financial, OSCA, OPD, ACC bay metrics, `prior_day_*` DoD baselines, and WTD sales/plan across 10 departments.
2. `fact_hourly_store_pulse` — Intra-day hourly sales, customer traffic, wait curves, and open task snapshots.
3. `fact_associate_schedules` — Associate shift windows, clock-in/call-out status, WTD hours, and safety/technical certifications.
4. `dim_skus` — Item master with floor/backroom inventory, appointment reservations, and in-transit quantities.
5. `sku_relationship_graph` — Directional graph linking compatible tire specs, approved price-match upgrades, and service bundles.
6. `fact_inbound_trucks` — Inbound trailer headers, origin DC, carrier, dock door assignment, seal/unload status, and ETAs.
7. `fact_truck_manifest_lines` — Line-item SKU quantities, pallet IDs, and staging priority flags per trailer.
8. `fact_mywalmart_tasks` — Open, overdue, and completed MyWalmart task records with priority, SLA due times, and SOP references.
9. `fact_shift_handoff_notes` — Shift-to-shift Coach and Store Manager continuity logs and unresolved task references.
10. `dim_one_walmart_kb` — Governing One Walmart policy & SOP clauses, numerical thresholds, and escalation owners.
11. `fact_teams_messages` — Store #2154 Microsoft Teams operational channel and direct dispatch log.
12. `fact_amp_communications` — Corporate/Divisional AMP mandates (`MANDATORY_CORPORATE`) and playbooks (`ROLE_RELEVANT`).
13. `fact_store_calendar_events` — Scheduled Store #2154 huddles, compliance cutoffs, vendor service windows, and Market Walks.
14. `fact_external_signals` — NWS weather advisories, local corridor traffic, competitor stockouts, and community events.
15. `fact_customer_feedback` — ACC, OPD 5-Star, and receipt survey ratings, sentiment, verbatims, and resolution links.
16. `dim_manager_profiles` — Manager role scope, overnight brief snapshot metadata, and learned personalization preferences.

---

## 4. Quickstart

### A. Run Locally with Hot Reload (`BACKEND=local`)

`start_demo.sh` automatically provisions `.venv` via `uv`, dynamically probes free IPv4/IPv6 loopback ports starting from `8080` (MCP server) and `5173` (Run-of-Show companion), synchronizes `CORS_ALLOWED_ORIGINS`, and enables `watchfiles` hot reloading:

```bash
cp .env.example .env   # optional local overrides
./start_demo.sh
```

Once started, open the printed URLs:
- **MCP Health Probe:** `http://127.0.0.1:8080/health`
- **MCP SSE / Streamable HTTP:** `http://127.0.0.1:8080/sse` and `http://127.0.0.1:8080/mcp`
- **5-Minute EBC Run of Show Companion:** `http://127.0.0.1:5173/walmart_demo_run_of_show.html`

### B. Deploy to Google Cloud Run (`deploy.sh`)

Deploy with the embedded SQLite mirror (`BACKEND=local`) or provision + seed all 16 BigQuery tables (`BACKEND=bigquery`):

```bash
GCP_PROJECT_ID="your-gcp-project-id" ./deploy.sh
GCP_PROJECT_ID="your-gcp-project-id" GCP_REGION="us-central1" ./deploy.sh --with-bigquery
```

> **Org-Policy Resilience:** If `iam.allowedPolicyMemberDomains` blocks `allUsers`, bind `roles/run.invoker` via `GEMINI_INVOKER_MEMBER="serviceAccount:service-<PROJECT_NUMBER>@gcp-sa-discoveryengine.iam.gserviceaccount.com" ./deploy.sh` or pass `NO_INVOKER_IAM_CHECK=true ./deploy.sh`.

### C. Seed Demo Field Emails & Register in Gemini Enterprise

```bash
./demo_emails/upload_to_gmail.py --dry-run && ./demo_emails/upload_to_outlook.py --dry-run
./demo_emails/upload_to_gmail.py --mode token --from-clipboard
./demo_emails/upload_to_outlook.py --mode token --from-clipboard
```

1. **MCP Connector:** Register `walmart-store-ops-mcp` at `https://<your-cloud-run-service>/sse` (or `/mcp`), plus **Gmail / Microsoft Outlook**.
2. **Memories:** Load `gemini_enterprise/memories/walmart_store_manager_memories.md`.
3. **Skills:** Upload `gemini_enterprise/skills/walmart-store-manager-brief/SKILL.md` and `gemini_enterprise/skills/walmart-brand-design/SKILL.md`.
4. **Schedules:** Configure the **5:00 AM Overnight Daily Brief** (`gemini_enterprise/schedules/daily_store_opening_schedule.md`) and **8:30 PM Evening Handoff** (`gemini_enterprise/schedules/evening_shift_handoff_schedule.md`).

---

## 5. Security & Verification Architecture

Built in strict compliance with `mandatory-secure-web-skills`:

- **Parameterized Queries Only:** 100% of SQLite (`?`) and BigQuery (`@param`) queries bind inputs safely with escaped `LIKE` wildcards (`\`).
- **Hardened HTTP & Container Layer:** Enforces HTTP method allow-listing (`GET`, `POST`, `OPTIONS`, `DELETE`; `405` on disallowed verbs), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, strict CSP headers, explicit loopback/allow-listed CORS origins, per-IP rate limiting, CSPRNG bearer auth fallback, and non-root `appuser` (`UID 10001`).
- **XSS-Safe UI & Automated Verification:** `walmart_demo_run_of_show.html` enforces byte-exact **SHA-256 CSP** hashes (`default-src 'none'`) and zero unsafe DOM sinks (`innerHTML`, `alert()`, etc.). Run tests with:

```bash
uv run pytest -v && bash -n start_demo.sh && bash -n deploy.sh
```
