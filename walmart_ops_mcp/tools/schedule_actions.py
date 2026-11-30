"""Associate shift schedule modification tool (update times, add, remove, swap shifts)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import secrets
from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.date_shift import current_store_date
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TIME_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALID_SCHEDULE_ACTIONS: frozenset[str] = frozenset(
    {"UPDATE_SHIFT", "ADD_SHIFT", "REMOVE_SHIFT", "SWAP_SHIFT"}
)
_VALID_ATTENDANCE_STATUSES: frozenset[str] = frozenset(
    {
        "CLOCKED_IN",
        "CALLED_OUT",
        "LATE_ARRIVAL",
        "SCHEDULED",
        "SCHEDULED_PM",
        "SCHEDULED_LATER",
        "ON_BREAK",
        "MEAL_BREAK",
        "SHIFT_COMPLETED",
    }
)
_OVERTIME_LIMIT_HOURS: float = 40.0


def _clean_opt(value: str | None, field_name: str, max_len: int = 120) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} must not contain newline characters.")
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains disallowed control characters.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} cannot exceed {max_len} characters.")
    return cleaned or None


def _clean_req(value: str | None, field_name: str, max_len: int = 120) -> str:
    cleaned = _clean_opt(value, field_name, max_len=max_len)
    if not cleaned:
        raise ValueError(f"{field_name} must be a non-empty string.")
    return cleaned


def _validate_hhmm(value: str, field_name: str) -> str:
    if not _TIME_HHMM_RE.match(value):
        raise ValueError(f"{field_name} must be in 24-hour HH:MM format (e.g. '07:00', '15:30').")
    return value


def _compute_shift_hours(start_hhmm: str, end_hhmm: str) -> float:
    sh, sm = (int(p) for p in start_hhmm.split(":"))
    eh, em = (int(p) for p in end_hhmm.split(":"))
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    diff = end_min - start_min
    if diff <= 0:
        diff += 24 * 60  # Overnight shift wrap (e.g., 21:00 -> 06:00)
    hours = round(diff / 60.0, 2)
    if hours > 16.0:
        raise ValueError("Calculated shift duration cannot exceed 16.0 hours.")
    return hours


def _append_note(prev_note: str | None, tag: str) -> str:
    base = (prev_note or "").strip()
    combined = f"{base} | {tag}" if base else tag
    return combined[:500]


def _resolve_associate(store: Any, target: str, department_id: str | None = None) -> dict[str, Any] | None:
    matches = store.query_associate_schedules(department_id=department_id, query=target)
    if not matches and department_id:
        matches = store.query_associate_schedules(query=target)
    if not matches:
        return None
    target_lower = target.lower()
    for row in matches:
        if (
            str(row.get("associate_id", "")).lower() == target_lower
            or str(row.get("win_number", "")).lower() == target_lower
            or str(row.get("full_name", "")).lower() == target_lower
        ):
            return row
    return matches[0]


def _overtime_check(row: dict[str, Any]) -> dict[str, Any]:
    wtd = float(row.get("wtd_worked_hours") or 0.0)
    sched = float(row.get("scheduled_hours") or 0.0)
    projected = round(wtd + sched, 2)
    return {
        "associate_id": str(row["associate_id"]),
        "full_name": str(row["full_name"]),
        "wtd_worked_hours": wtd,
        "scheduled_hours": sched,
        "projected_wtd_hours": projected,
        "overtime_risk": projected > _OVERTIME_LIMIT_HOURS,
        "policy_sop_id": "OW-POL-PPL-219",
    }


def modify_associate_schedule(
    action: str,
    associate_name_or_id: str,
    scheduled_start: str | None = None,
    scheduled_end: str | None = None,
    shift_date: str | None = None,
    department_id: str | None = None,
    current_assigned_zone: str | None = None,
    attendance_status: str | None = None,
    role_title: str | None = None,
    certifications: str | None = None,
    swap_with_associate: str | None = None,
    reason: str = "Store Manager schedule adjustment",
) -> dict[str, Any]:
    """Modify Store #2154 associate shift schedules in `fact_associate_schedules`.

    Supports four actions:
    - `UPDATE_SHIFT`: Change an existing associate's start/end times (recalculates `scheduled_hours`),
      shift date, department, assigned zone, role, or attendance status.
    - `ADD_SHIFT`: Add a new associate shift to the schedule (requires `scheduled_start` and `scheduled_end`).
    - `REMOVE_SHIFT`: Remove an associate's shift from the active schedule.
    - `SWAP_SHIFT`: Swap shift times, date, and assigned zone between `associate_name_or_id` and
      `swap_with_associate` while preserving each associate's identity, certifications, and WTD hours.

    Args:
        action: One of 'UPDATE_SHIFT', 'ADD_SHIFT', 'REMOVE_SHIFT', 'SWAP_SHIFT'.
        associate_name_or_id: Target associate's full name, associate_id (e.g. 'ASC-2106'), or WIN.
        scheduled_start: Shift start time in 24-hour HH:MM format (e.g. '07:00', '13:00').
        scheduled_end: Shift end time in 24-hour HH:MM format (e.g. '15:30', '22:00').
        shift_date: Optional shift date in YYYY-MM-DD format (defaults to today's store date for new shifts).
        department_id: Optional home department ID (e.g. 'DEPT-10', 'DEPT-09', 'DEPT-OPD').
        current_assigned_zone: Optional active floor/bay/counter zone assignment.
        attendance_status: Optional status ('CLOCKED_IN', 'SCHEDULED', 'SCHEDULED_PM', 'CALLED_OUT', etc.).
        role_title: Optional job title (used when adding a new associate or updating role).
        certifications: Optional comma-separated certifications (used when adding/updating an associate).
        swap_with_associate: Second associate name, ID, or WIN (required when `action='SWAP_SHIFT'`).
        reason: Operational justification logged to `shift_note`.
    """
    cfg = get_settings()
    store = get_store(cfg)

    act = _clean_req(action, "action", 30).upper()
    if act not in _VALID_SCHEDULE_ACTIONS:
        raise ValueError(f"action must be one of: {', '.join(sorted(_VALID_SCHEDULE_ACTIONS))}.")

    target_name_or_id = _clean_req(associate_name_or_id, "associate_name_or_id", 120)
    clean_start = _clean_opt(scheduled_start, "scheduled_start", 10)
    clean_end = _clean_opt(scheduled_end, "scheduled_end", 10)
    clean_date = _clean_opt(shift_date, "shift_date", 20)
    clean_dept = _clean_opt(department_id, "department_id", 40)
    clean_zone = _clean_opt(current_assigned_zone, "current_assigned_zone", 120)
    clean_att = _clean_opt(attendance_status, "attendance_status", 40)
    clean_role = _clean_opt(role_title, "role_title", 120)
    clean_certs = _clean_opt(certifications, "certifications", 200)
    clean_swap = _clean_opt(swap_with_associate, "swap_with_associate", 120)
    clean_reason = _clean_opt(reason, "reason", 300) or "Store Manager schedule adjustment"

    if clean_start is not None:
        _validate_hhmm(clean_start, "scheduled_start")
    if clean_end is not None:
        _validate_hhmm(clean_end, "scheduled_end")
    if clean_date is not None and not _DATE_ISO_RE.match(clean_date):
        raise ValueError("shift_date must be in YYYY-MM-DD format.")
    if clean_att is not None:
        clean_att = clean_att.upper()
        if clean_att not in _VALID_ATTENDANCE_STATUSES:
            raise ValueError(
                f"attendance_status must be one of: {', '.join(sorted(_VALID_ATTENDANCE_STATUSES))}."
            )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    change_id = f"SCH-{cfg.store_id}-{secrets.token_hex(3).upper()}"

    if act == "ADD_SHIFT":
        if not clean_start or not clean_end:
            raise ValueError("ADD_SHIFT requires both scheduled_start and scheduled_end (HH:MM).")
        existing = _resolve_associate(store, target_name_or_id, clean_dept)
        hours = _compute_shift_hours(clean_start, clean_end)
        today_str = current_store_date().isoformat()
        if existing is not None:
            record = dict(existing)
            record["shift_date"] = clean_date or str(existing.get("shift_date") or today_str)
            record["scheduled_start"] = clean_start
            record["scheduled_end"] = clean_end
            record["scheduled_hours"] = hours
            if clean_dept:
                record["home_department_id"] = clean_dept.upper()
            if clean_zone:
                record["current_assigned_zone"] = clean_zone
            if clean_role:
                record["role_title"] = clean_role
            if clean_certs is not None:
                record["certifications"] = clean_certs
            record["attendance_status"] = clean_att or "SCHEDULED"
            record["shift_note"] = _append_note(
                existing.get("shift_note"),
                f"Shift added/updated ({clean_start}-{clean_end}) at {now_iso}: {clean_reason}",
            )
            saved = store.upsert_associate_schedule(record, is_new=False)
        else:
            slug = re.sub(r"[^a-z0-9]+", ".", target_name_or_id.lower()).strip(".") or "associate"
            dept_val = clean_dept.upper() if clean_dept else "STOREWIDE"
            record = {
                "associate_id": f"ASC-{secrets.randbelow(8000) + 2200}",
                "win_number": f"WIN-{secrets.randbelow(899999) + 100000}",
                "full_name": target_name_or_id,
                "role_title": clean_role or "Store Associate",
                "home_department_id": dept_val,
                "shift_date": clean_date or today_str,
                "scheduled_start": clean_start,
                "scheduled_end": clean_end,
                "scheduled_hours": hours,
                "wtd_worked_hours": 0.0,
                "attendance_status": clean_att or "SCHEDULED",
                "certifications": clean_certs or "",
                "current_assigned_zone": clean_zone or f"{dept_val} Floor",
                "teams_handle": f"@{slug}",
                "shift_note": f"Added to schedule ({clean_start}-{clean_end}) at {now_iso}: {clean_reason}",
            }
            saved = store.upsert_associate_schedule(record, is_new=True)
        return {
            "status": "added",
            "change_id": change_id,
            "action": act,
            "store_id": cfg.store_id,
            "updated_at": now_iso,
            "associate": saved,
            "overtime_checks": [_overtime_check(saved)],
            "confirmation_message": (
                f"Added shift for {saved['full_name']} ({saved['associate_id']}): "
                f"{saved['scheduled_start']}–{saved['scheduled_end']} ({saved['scheduled_hours']}h) in {saved['home_department_id']}."
            ),
            "bigquery_metadata": build_bq_metadata(["fact_associate_schedules"], 1, cfg),
        }

    if act == "REMOVE_SHIFT":
        existing = _resolve_associate(store, target_name_or_id, clean_dept)
        if existing is None:
            raise ValueError(f"Associate not found in schedule: {target_name_or_id}")
        removed = store.delete_associate_schedule(str(existing["associate_id"]))
        return {
            "status": "removed",
            "change_id": change_id,
            "action": act,
            "store_id": cfg.store_id,
            "updated_at": now_iso,
            "reason": clean_reason,
            "removed_shift": removed or existing,
            "confirmation_message": (
                f"Removed {existing['full_name']} ({existing['associate_id']}) from the "
                f"{existing['shift_date']} {existing['scheduled_start']}–{existing['scheduled_end']} schedule."
            ),
            "bigquery_metadata": build_bq_metadata(["fact_associate_schedules"], 1, cfg),
        }

    if act == "SWAP_SHIFT":
        if not clean_swap:
            raise ValueError("SWAP_SHIFT requires swap_with_associate (name, associate_id, or WIN).")
        assoc_a = _resolve_associate(store, target_name_or_id, clean_dept)
        if assoc_a is None:
            raise ValueError(f"Primary associate not found in schedule: {target_name_or_id}")
        assoc_b = _resolve_associate(store, clean_swap)
        if assoc_b is None:
            raise ValueError(f"Swap partner not found in schedule: {clean_swap}")
        if str(assoc_a["associate_id"]).upper() == str(assoc_b["associate_id"]).upper():
            raise ValueError("Cannot swap an associate with themselves.")

        new_a = dict(assoc_a)
        new_b = dict(assoc_b)
        for field in ("shift_date", "scheduled_start", "scheduled_end", "scheduled_hours", "current_assigned_zone"):
            new_a[field], new_b[field] = assoc_b[field], assoc_a[field]
        if clean_dept:
            new_a["home_department_id"] = clean_dept.upper()
        new_a["shift_note"] = _append_note(
            assoc_a.get("shift_note"),
            f"Swapped shift with {assoc_b['full_name']} ({new_a['scheduled_start']}-{new_a['scheduled_end']}) at {now_iso}: {clean_reason}",
        )
        new_b["shift_note"] = _append_note(
            assoc_b.get("shift_note"),
            f"Swapped shift with {assoc_a['full_name']} ({new_b['scheduled_start']}-{new_b['scheduled_end']}) at {now_iso}: {clean_reason}",
        )
        saved_a = store.upsert_associate_schedule(new_a, is_new=False)
        saved_b = store.upsert_associate_schedule(new_b, is_new=False)
        return {
            "status": "swapped",
            "change_id": change_id,
            "action": act,
            "store_id": cfg.store_id,
            "updated_at": now_iso,
            "reason": clean_reason,
            "associates": [saved_a, saved_b],
            "overtime_checks": [_overtime_check(saved_a), _overtime_check(saved_b)],
            "confirmation_message": (
                f"Swapped shifts between {saved_a['full_name']} ({saved_a['scheduled_start']}–{saved_a['scheduled_end']}) "
                f"and {saved_b['full_name']} ({saved_b['scheduled_start']}–{saved_b['scheduled_end']})."
            ),
            "bigquery_metadata": build_bq_metadata(["fact_associate_schedules"], 2, cfg),
        }

    # UPDATE_SHIFT
    existing = _resolve_associate(store, target_name_or_id, clean_dept)
    if existing is None:
        raise ValueError(f"Associate not found in schedule: {target_name_or_id}")
    if not any([clean_start, clean_end, clean_date, clean_dept, clean_zone, clean_att, clean_role, clean_certs]):
        raise ValueError(
            "UPDATE_SHIFT requires at least one field to change (scheduled_start, scheduled_end, shift_date, "
            "department_id, current_assigned_zone, attendance_status, role_title, or certifications)."
        )

    updated = dict(existing)
    new_start = clean_start or str(existing["scheduled_start"])
    new_end = clean_end or str(existing["scheduled_end"])
    updated["scheduled_start"] = new_start
    updated["scheduled_end"] = new_end
    if clean_start is not None or clean_end is not None:
        updated["scheduled_hours"] = _compute_shift_hours(new_start, new_end)
    if clean_date:
        updated["shift_date"] = clean_date
    if clean_dept:
        updated["home_department_id"] = clean_dept.upper()
    if clean_zone:
        updated["current_assigned_zone"] = clean_zone
    if clean_att:
        updated["attendance_status"] = clean_att
    if clean_role:
        updated["role_title"] = clean_role
    if clean_certs is not None:
        updated["certifications"] = clean_certs

    updated["shift_note"] = _append_note(
        existing.get("shift_note"),
        f"Schedule updated ({new_start}-{new_end}) at {now_iso}: {clean_reason}",
    )
    saved = store.upsert_associate_schedule(updated, is_new=False)
    return {
        "status": "updated",
        "change_id": change_id,
        "action": act,
        "store_id": cfg.store_id,
        "updated_at": now_iso,
        "previous_shift": {
            "shift_date": existing["shift_date"],
            "scheduled_start": existing["scheduled_start"],
            "scheduled_end": existing["scheduled_end"],
            "scheduled_hours": existing["scheduled_hours"],
            "home_department_id": existing["home_department_id"],
            "current_assigned_zone": existing["current_assigned_zone"],
            "attendance_status": existing["attendance_status"],
        },
        "associate": saved,
        "overtime_checks": [_overtime_check(saved)],
        "confirmation_message": (
            f"Updated {saved['full_name']} ({saved['associate_id']}) shift to "
            f"{saved['scheduled_start']}–{saved['scheduled_end']} ({saved['scheduled_hours']}h) in {saved['current_assigned_zone']}."
        ),
        "bigquery_metadata": build_bq_metadata(["fact_associate_schedules"], 1, cfg),
    }
