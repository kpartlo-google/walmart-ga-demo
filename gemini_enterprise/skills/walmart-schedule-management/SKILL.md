---
name: walmart-schedule-management
description: Manages Walmart Supercenter #2154 associate shift schedules and break rotations via `walmart-store-ops-mcp` (`get_associate_schedules`, `modify_associate_schedule`, `move_associates_to_break`, and `search_one_walmart_kb`). Handles updating shift start/end times or zones, adding new shifts, removing shifts, swapping shifts between associates, and moving associates to paid rest or meal breaks while enforcing One Walmart People Operations (`OW-POL-PPL-219`) overtime and certification guardrails. Use whenever a Store Manager or Coach asks to change a shift, extend/shorten hours, add or remove someone from the schedule, swap two associates' shifts, reassign a floor/bay zone, or rotate associates onto breaks. Don't use for read-only Daily Briefs, price adjustments, or inventory re-orders.
---

# Walmart Store #2154 — Schedule & Workforce Management Skill

Use this skill whenever a manager requests a shift modification, associate swap, schedule addition/removal, zone reassignment, or break rotation at **Walmart Supercenter #2154**.

---

## Pre-Change Checks (`OW-POL-PPL-219`)

Before mutating `fact_associate_schedules`, verify live roster state and compliance:

1. **Inspect Current Roster:** Call `get_associate_schedules` for the target associate(s) (and swap partner, if applicable) to check current `scheduled_start`, `scheduled_end`, `wtd_worked_hours`, `attendance_status`, `current_assigned_zone`, and `certifications`.
2. **Verify Governing Policy (`OW-POL-PPL-219` / `OW-SOP-ACC-104`):**
   - **Overtime Guardrail:** Flag whenever `wtd_worked_hours + scheduled_hours > 40.0`. Warn the manager explicitly before extending or adding a shift that creates overtime.
   - **Safety & Technical Certification Boundaries:**
     - Never assign an associate to **Auto Care Center (`DEPT-10`) service bays / tire mounting / lift operations** unless their `certifications` include `TIA_CERTIFIED_TECH` (`ACC_SERVICE_WRITER` may only cover the counter register and staging).
     - Never assign **powered lifting equipment / dock unloading** without `FORKLIFT_PLE`, or **hazmat battery core manifests** without `HAZMAT_SHIPPER`.
   - If a requested swap or reassignment violates a safety certification, **halt and alert the manager** with a compliant alternative (e.g., a certified cross-trained associate from `get_associate_schedules`).

---

## Supported Schedule Actions

### 1. Modify an Existing Shift (`modify_associate_schedule`, `action="UPDATE_SHIFT"`)
- Use for changing `scheduled_start` / `scheduled_end` (24-hour `HH:MM`, e.g., `07:00`, `16:30`), `shift_date` (`YYYY-MM-DD`), `department_id`, `current_assigned_zone`, `attendance_status`, `role_title`, or `certifications`.
- `scheduled_hours` is recalculated automatically (including overnight shifts like `21:00` → `06:00`).

### 2. Add a Shift (`modify_associate_schedule`, `action="ADD_SHIFT"`)
- Requires `associate_name_or_id`, `scheduled_start`, and `scheduled_end` (ask concisely if start/end times weren't provided).
- Include `department_id`, `role_title`, `current_assigned_zone`, and `certifications` when provided.

### 3. Remove a Shift (`modify_associate_schedule`, `action="REMOVE_SHIFT"`)
- Removes the associate's shift from the active schedule and returns the removed shift summary.
- If removing a key role creates a coverage gap (e.g., leaves ACC below 2 `TIA_CERTIFIED_TECH` associates per `OW-SOP-ACC-104`), note the coverage impact in the confirmation response.

### 4. Swap Shifts Between Two Associates (`modify_associate_schedule`, `action="SWAP_SHIFT"`)
- Requires `associate_name_or_id` and `swap_with_associate`.
- Exchanges `shift_date`, `scheduled_start`, `scheduled_end`, `scheduled_hours`, and `current_assigned_zone` while preserving each associate's identity, `certifications`, and `wtd_worked_hours`.
- Verify both associates' certifications match their new assigned zones before executing.

### 5. Rotate Associates to Break (`move_associates_to_break`)
- Use when moving clocked-in associates onto `PAID_15_MIN_REST`, `MEAL_BREAK_30_MIN`, `MEAL_BREAK_60_MIN`, or `EARLY_BREAK_VOLUME_FLEX` during reduced customer volume.

---

## Response Format
After executing a schedule change, return a concise confirmation summarizing:
- **Change ID & Action** (`change_id`, `action`)
- **Before → After** (shift times, hours, department/zone, attendance status)
- **Compliance Status** (`overtime_risk` check per `OW-POL-PPL-219` and any certification/coverage callouts)
- **Optional Next Step** (e.g., offering to notify the Coach/Team Lead via `send_teams_chat` or log it in `log_shift_handoff_note`).
