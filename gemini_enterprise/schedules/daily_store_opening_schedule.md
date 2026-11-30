# Autonomous Schedule: Overnight Daily Brief — Field Manager Morning Readiness

## Schedule Configuration

- **Schedule Name:** `Overnight Daily Brief — Store #2154 Field Manager Brief`
- **Cadence:** Daily Overnight at **5:00 AM Local Time** (generated before opening managers and Store Manager arrive)
- **Cron Expression:** `0 5 * * *`
- **Time Zone:** `America/Chicago` (Bentonville / Rogers Central Time)
- **Target Persona:** Field & Store Managers, Walmart Supercenter #2154

## Required Gemini Enterprise Workspace Setup

1. **Active Connectors:**
   - **`walmart-store-ops-mcp`** (BigQuery-backed store telemetry, day-over-day baselines, manager brief context/preferences, AMP communications, calendar & external signals, customer feedback, MyWalmart tasks, shift handoffs, One Walmart KB, and advisory action tools)
   - **Gmail / Microsoft Outlook** (overnight Coach emails, vendor/equipment tickets, compliance notices, and Market Walk pre-reads)
   - **Microsoft Teams** (Coach and Team Lead shift channels)
2. **Uploaded Workspace Skills (Auto-Discovered by Gemini):**
   - `walmart-store-manager-brief`
   - `walmart-brand-design`
3. **Active Memories:**
   - `walmart_store_manager_memories.md`

---

## Scheduled Prompt (Copy into Gemini Enterprise Schedules)

```text
Prepare my overnight Daily Brief for Store #2154 so it is ready before I start my workday. Using my manager context and brief preferences as a static point-in-time snapshot at generation time, identify the top priorities I should focus on first, explain why each matters with supporting metrics and what changed since yesterday, connect relevant cross-source context—including mandatory corporate and role-relevant AMP communications, my calendar, weather or local external signals, customer feedback, overnight shift handoffs, and overnight inbox messages—and suggest clear, policy-grounded advisory next steps.
```

---

## Expected Autonomous Behavior

- **Overnight Snapshot Readiness (PRD 2001 AC 1.1):** Executes automatically ahead of the manager's workday start (`5:00 AM CT`, matching the overnight data snapshot window), remaining available throughout the day as a stable point-in-time brief without continuously regenerating mid-day.
- **Role-Aware & Personalized Delivery (AC 1.2 & AC 5.2):** Automatically applies `walmart_store_manager_memories.md`, `walmart-store-manager-brief`, and `walmart-brand-design`—tailoring priority focus, layout, and detail level to the manager's profile and learned preferences while keeping all `MANDATORY_CORPORATE` AMP compliance notices visible.
- **Cross-Source Synthesis & Conversational Launchpad:** Dynamically pulls store performance and yesterday deltas, staffing, freight, MyWalmart tasks, handoffs, AMP/Teams, calendar/weather/competitor signals, customer feedback, One Walmart SOPs, and overnight emails to produce an answer-first brief ready for follow-up questions and direct task/Teams actioning during the day.
