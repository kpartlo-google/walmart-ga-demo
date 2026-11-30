# Autonomous Schedule: End Your Day — Closing-to-Overnight Shift Handoff & MyWalmart Backlog Digest

## Schedule Configuration

- **Schedule Name:** `End Your Day — Store #2154 Closing-to-Overnight Shift Handoff Digest`
- **Cadence:** Daily at **8:30 PM Local Time**
- **Cron Expression:** `30 20 * * *`
- **Time Zone:** `America/Chicago` (Bentonville / Rogers Central Time)
- **Target Persona:** Store Manager & Closing / Overnight Coaches, Walmart Supercenter #2154

## Required Gemini Enterprise Workspace Setup

1. **Active Connectors:**
   - **`walmart-store-ops-mcp`** (BigQuery-backed store operations telemetry, One Walmart KB, MyWalmart tasks, shift handoffs, and store collaboration tools)
   - **Gmail / Microsoft Outlook** (intra-day vendor repair updates, compliance escalations, and Market Director notes)
   - **Microsoft Teams** (Closing and Overnight Coach channels)
2. **Uploaded Workspace Skills (Auto-Discovered by Gemini):**
   - `walmart-store-manager-brief`
   - `walmart-brand-design`
3. **Active Prescriptive Memory:**
   - `walmart_store_manager_memories.md`

---

## Scheduled Prompt (Copy into Gemini Enterprise Schedules)

```text
Prepare my 8:30 PM End Your Day wrap-up and Closing-to-Overnight shift handoff digest for Store #2154 ahead of the 9:00 PM Overnight Coach turnover. Summarize how our departments, digital pickup, and Auto Care Center finished against today's targets, highlight every unresolved or overdue MyWalmart task that must carry into the overnight handoff, check inbound truck manifests against Overnight stocking and certified associate coverage, pull any afternoon vendor or Market updates from my email, log a clean shift handoff note for the Overnight team, and give me the top three priorities to set up tomorrow's opening walk.
```

---

## Expected Autonomous Behavior

- Gemini autonomously discovers `walmart-store-manager-brief` and `walmart-brand-design` while enforcing the governance hurdles and formulas in `walmart_store_manager_memories.md`.
- Synthesizes full-day store performance, associate coverage, overnight freight arrivals, open/overdue MyWalmart tasks, **One Walmart** SOP requirements, and intra-day **Gmail / Microsoft Outlook** threads—logging a structured shift handoff entry (including all unresolved `CRITICAL`/`HIGH` MyWalmart tasks) and rendering a self-contained **Walmart-branded interactive HTML End-of-Day digest**.
