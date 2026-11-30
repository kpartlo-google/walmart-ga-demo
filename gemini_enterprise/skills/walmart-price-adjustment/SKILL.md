---
name: walmart-price-adjustment
description: Governs store-initiated retail price adjustments, rollbacks, CVP markdowns, damaged-packaging discounts, and customer price-match overrides at Walmart Supercenter #2154 via `walmart-store-ops-mcp`. Enforces One Walmart Pricing Governance (`OW-POL-PRC-305`) and Tire Appointment Price-Match (`OW-SOP-ACC-312`) through a concise intake, preview, and explicit manager confirmation workflow before publishing to POS registers and electronic shelf labels. Use whenever a Store Manager or Coach asks to change a product price, apply a rollback or CVP markdown, match a competitor price, or process a price override. Don't use for read-only Daily Briefs, inventory re-orders, or associate scheduling.
---

# Walmart Store #2154 — Governed Price Adjustment Workflow

Use this skill whenever a manager requests a retail price change, rollback, CVP markdown, damaged-packaging discount, or customer price-match override at **Walmart Supercenter #2154**.

---

## Mandatory 3-Step Workflow (`OW-POL-PRC-305`)

Never publish a price change without completing all three steps in order:

### Step 1 — Lookup & Collect Required Details
1. **Verify SKU & Policy:** Call `search_skus` (to check current `retail_price_usd`, `sku_id`, and `department_id`) and, if relevant, `search_one_walmart_kb` for `OW-POL-PRC-305` (or `OW-SOP-ACC-312` for tire appointment upgrades).
2. **Ensure all required intake fields are provided:**
   - `product_name` (and `sku_id` if matched)
   - `new_price_usd`
   - `reason_code` — must be one of:
     - `COMPETITOR_MATCH`
     - `CVP_MARKDOWN`
     - `ROLLBACK`
     - `DAMAGED_PACKAGING`
     - `APPOINTMENT_PRICE_MATCH`
   - `reason_notes` — brief justification/evidence (e.g., competitor name & price, short-dated/damage note, or customer appointment ID)
   - `effective_immediately` — publish immediately to POS & electronic shelf labels (`True`, default) or schedule for the next price batch (`False`)
   - `market_manager_approval_id` — **required** whenever reducing a catalog SKU's retail price by **`> 15.0%`**
3. **If any required field is missing:** Ask the manager for **only the missing details** in a single, concise message (e.g., *"To preview this price change under `OW-POL-PRC-305`, please confirm the reason category (`COMPETITOR_MATCH`, `CVP_MARKDOWN`, `ROLLBACK`, `DAMAGED_PACKAGING`, or `APPOINTMENT_PRICE_MATCH`) and a quick justification note—plus Market Manager approval ID if the cut exceeds 15%."*).

### Step 2 — Generate & Present Preview (`confirm=False`)
1. Call `change_product_price(..., confirm=False)` once all required fields are collected.
   - If the tool returns `status: "needs_input"`, ask the manager for the exact `missing_fields` listed.
   - When it returns `status: "pending_confirmation"`, retain the returned `confirmation_token`.
2. Present a crisp **Price Adjustment Preview** in chat showing:
   - **Item & SKU** (`product_name`, `sku_id`, `department_id`)
   - **Price Change**: Current Price → New Price (`$delta` / `%delta`)
   - **Reason**: `reason_code` — `reason_notes`
   - **POS / ESL Timing**: Immediate publish vs. next price batch
   - **Governance**: `OW-POL-PRC-305` status (and `market_manager_approval_id` if `> 15.0%` reduction)
3. Ask the manager for **explicit confirmation** before submitting (e.g., *"Reply **Confirm** to publish this price change to Store #2154 POS and shelf labels."*).

### Step 3 — Commit After Explicit Confirmation (`confirm=True`)
1. Only after the manager explicitly confirms, call `change_product_price(..., confirm=True, confirmation_token=<token>)` with the exact same parameters used in Step 2.
2. Report the returned `price_change_id`, `pos_sync_status`, updated price, and timestamp concisely.
3. If the manager changes any detail (e.g., adjusts the target price or timing) instead of confirming, re-run **Step 2 (`confirm=False`)** to generate a fresh preview and token.

---

## Guardrails
- **Fail Closed:** If `walmart-store-ops-mcp` returns an error or rejects an expired/mismatched `confirmation_token`, surface the exact error and re-run Step 2 rather than guessing or fabricating a confirmation receipt.
- **No Unprompted Commits:** Never pass `confirm=True` in the same turn as `confirm=False`—always wait for the manager's reply between Step 2 and Step 3.
