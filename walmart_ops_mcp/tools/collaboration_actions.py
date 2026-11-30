"""Mutating collaboration and operational action tools (Teams, Handoffs, Preferences, MyWalmart Tasks)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import secrets
from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata

_VALID_URGENCIES: frozenset[str] = frozenset({"NORMAL", "HIGH", "CRITICAL"})
_VALID_PRIORITIES: frozenset[str] = frozenset({"LOW", "NORMAL", "MEDIUM", "HIGH", "CRITICAL"})
_VALID_TASK_STATUSES: frozenset[str] = frozenset(
    {"OPEN", "IN_PROGRESS", "OVERDUE", "COMPLETED", "DEFERRED_HANDOFF"}
)
_VALID_PREFERENCE_SOURCES: frozenset[str] = frozenset(
    {"explicit_conversation", "implicit_interaction", "format_request"}
)
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize_optional_text(
    value: str | None,
    field_name: str,
    max_len: int,
    allow_newlines: bool = False,
) -> str | None:
    """Validate optional text against type, control chars, newlines, and length limits."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if not allow_newlines and ("\r" in value or "\n" in value):
        raise ValueError(f"{field_name} must not contain newline characters.")
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains disallowed control characters.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} cannot exceed {max_len} characters.")
    return cleaned or None


def _sanitize_text(
    value: str | None,
    field_name: str,
    max_len: int,
    allow_newlines: bool = False,
) -> str:
    """Validate required non-empty text against control characters and length limits."""
    cleaned = _sanitize_optional_text(
        value,
        field_name,
        max_len,
        allow_newlines=allow_newlines,
    )
    if not cleaned:
        raise ValueError(f"{field_name} must be a non-empty string.")
    return cleaned


def send_teams_chat(
    recipient_or_channel: str,
    message_body: str,
    urgency: str = "NORMAL",
    related_department_id: str | None = None,
    linked_task_id: str | None = None,
    sender_name: str = "Rachel Lin (Store Manager #2154)",
) -> dict[str, Any]:
    """Dispatch an operational Microsoft Teams message to a Store #2154 channel or Coach/Lead.

    Persists the message into `fact_teams_messages` and returns a delivery receipt along with
    recent channel context.

    Args:
        recipient_or_channel: Target Teams channel (e.g. '#store-2154-acc-ops') or @handle / name (<= 120 chars).
        message_body: Actionable message body to send (<= 2000 chars).
        urgency: Message urgency ('NORMAL', 'HIGH', or 'CRITICAL').
        related_department_id: Optional department ID tag (e.g. 'DEPT-10').
        linked_task_id: Optional MyWalmart task ID reference (e.g. 'MW-TSK-9018').
        sender_name: Display name of the sender (defaults to Rachel Lin, Store Manager #2154).
    """
    cfg = get_settings()
    store = get_store(cfg)

    recipient = _sanitize_text(recipient_or_channel, "recipient_or_channel", 120, allow_newlines=False)
    body = _sanitize_text(message_body, "message_body", 2000, allow_newlines=True)
    sender = _sanitize_text(
        sender_name or "Rachel Lin (Store Manager #2154)",
        "sender_name",
        120,
        allow_newlines=False,
    )

    urgency_norm = (urgency or "NORMAL").strip().upper()
    if urgency_norm not in _VALID_URGENCIES:
        raise ValueError("urgency must be one of: NORMAL, HIGH, CRITICAL.")

    dept_clean = (
        _sanitize_text(related_department_id, "related_department_id", 40).upper()
        if related_department_id and related_department_id.strip()
        else None
    )
    task_clean = (
        _sanitize_text(linked_task_id, "linked_task_id", 60).upper()
        if linked_task_id and linked_task_id.strip()
        else None
    )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record: dict[str, Any] = {
        "message_id": f"TMS-{cfg.store_id}-{secrets.token_hex(4).upper()}",
        "sent_at": now_iso,
        "sender_name": sender,
        "recipient_or_channel": recipient,
        "urgency": urgency_norm,
        "related_department_id": dept_clean,
        "linked_task_id": task_clean,
        "message_body": body,
        "delivery_status": "DELIVERED",
    }

    recent = store.insert_teams_message(record)
    return {
        "status": "sent",
        "store_id": cfg.store_id,
        "message": record,
        "recent_channel_messages": recent,
        "bigquery_metadata": build_bq_metadata(["fact_teams_messages"], len(recent), cfg),
    }


def log_shift_handoff_note(
    from_shift: str,
    to_shift: str,
    author_name: str,
    summary_notes: str,
    author_role: str = "Store Manager",
    department_id: str = "STOREWIDE",
    unresolved_task_ids: str = "",
    priority_level: str = "HIGH",
) -> dict[str, Any]:
    """Create a formal Store #2154 shift-to-shift handoff note in `fact_shift_handoff_notes`.

    Args:
        from_shift: Outgoing shift window (e.g. 'OPENING', 'MIDDAY', 'CLOSING', 'OVERNIGHT').
        to_shift: Incoming shift window (e.g. 'MIDDAY', 'CLOSING', 'OVERNIGHT', 'OPENING').
        author_name: Name of the leader logging the handoff (e.g. 'Rachel Lin').
        summary_notes: Structured operational summary and follow-up expectations.
        author_role: Role title of the author (defaults to 'Store Manager').
        department_id: Target department ID or 'STOREWIDE'.
        unresolved_task_ids: Optional comma-separated MyWalmart task IDs carried into next shift.
        priority_level: Priority level ('LOW', 'NORMAL', 'MEDIUM', 'HIGH', or 'CRITICAL').
    """
    cfg = get_settings()
    store = get_store(cfg)

    clean_from = _sanitize_text(from_shift, "from_shift", 40).upper()
    clean_to = _sanitize_text(to_shift, "to_shift", 40).upper()
    clean_author = _sanitize_text(author_name, "author_name", 120)
    clean_role = _sanitize_text(author_role or "Store Manager", "author_role", 80)
    clean_summary = _sanitize_text(summary_notes, "summary_notes", 3000, allow_newlines=True)
    clean_dept = _sanitize_text(department_id or "STOREWIDE", "department_id", 40).upper()

    prio_norm = (priority_level or "HIGH").strip().upper()
    if prio_norm not in _VALID_PRIORITIES:
        raise ValueError("priority_level must be one of: LOW, NORMAL, MEDIUM, HIGH, CRITICAL.")

    clean_unresolved = ""
    if unresolved_task_ids and unresolved_task_ids.strip():
        clean_unresolved = _sanitize_text(unresolved_task_ids, "unresolved_task_ids", 500)

    now = datetime.now(timezone.utc)
    record: dict[str, Any] = {
        "handoff_id": f"HND-{cfg.store_id}-{secrets.token_hex(4).upper()}",
        "shift_date": now.strftime("%Y-%m-%d"),
        "created_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "from_shift": clean_from,
        "to_shift": clean_to,
        "author_name": clean_author,
        "author_role": clean_role,
        "department_id": clean_dept,
        "priority_level": prio_norm,
        "summary_notes": clean_summary,
        "unresolved_task_ids": clean_unresolved,
        "acknowledged_by": "",
    }

    created = store.insert_shift_handoff_note(record)
    return {
        "status": "logged",
        "store_id": cfg.store_id,
        "handoff_note": created,
        "bigquery_metadata": build_bq_metadata(["fact_shift_handoff_notes"], 1, cfg),
    }


def _validate_enum_opt(
    value: str | None,
    valid_values: frozenset[str],
    field_name: str,
    max_len: int = 40,
) -> str | None:
    """Validate and uppercase an optional enum string against an allow-list."""
    cleaned = _sanitize_optional_text(value, field_name, max_len, allow_newlines=False)
    if cleaned is None:
        return None
    normalized = cleaned.upper()
    if normalized not in valid_values:
        allowed = ", ".join(sorted(valid_values))
        raise ValueError(f"{field_name} must be one of: {allowed}.")
    return normalized


def save_manager_preference(
    manager_id: str = "MGR-2154-01",
    preference_note: str = "",
    preference_source: str = "explicit_conversation",
    preferred_layout_style: str | None = None,
    preferred_detail_level: str | None = None,
    priority_focus_topics: str | None = None,
) -> dict[str, Any]:
    """Persist learned daily brief preferences for a Store #2154 manager in `dim_manager_profiles`.

    Mandatory corporate/safety visibility is always preserved regardless of layout or topic
    preferences.

    Args:
        manager_id: Manager profile identifier (defaults to 'MGR-2154-01').
        preference_note: Natural-language preference note to append to learned preferences.
        preference_source: Source ('explicit_conversation', 'implicit_interaction', or 'format_request').
        preferred_layout_style: Optional brief layout preference (e.g. 'action_cards_first').
        preferred_detail_level: Optional brief detail preference (e.g. 'concise_bullets').
        priority_focus_topics: Optional comma-separated priority focus topics.
    """
    cfg = get_settings()
    store = get_store(cfg)

    clean_mgr_id = _sanitize_text(manager_id, "manager_id", 60, allow_newlines=False).upper()
    clean_source = _sanitize_text(
        preference_source, "preference_source", 40, allow_newlines=False
    ).lower()
    if clean_source not in _VALID_PREFERENCE_SOURCES:
        raise ValueError(
            "preference_source must be one of: explicit_conversation, implicit_interaction, format_request."
        )

    clean_note = _sanitize_optional_text(
        preference_note, "preference_note", 1000, allow_newlines=True
    )
    clean_layout = _sanitize_optional_text(
        preferred_layout_style, "preferred_layout_style", 120, allow_newlines=False
    )
    clean_detail = _sanitize_optional_text(
        preferred_detail_level, "preferred_detail_level", 80, allow_newlines=False
    )
    clean_topics = _sanitize_optional_text(
        priority_focus_topics, "priority_focus_topics", 500, allow_newlines=False
    )

    if not any((clean_note, clean_layout, clean_detail, clean_topics)):
        raise ValueError(
            "At least one preference value (preference_note, preferred_layout_style, "
            "preferred_detail_level, or priority_focus_topics) must be non-empty."
        )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    preference_entry = (
        {"updated_at": now_iso, "source": clean_source, "note": clean_note}
        if clean_note is not None
        else None
    )

    updated_profile = store.upsert_manager_preference(
        manager_id=clean_mgr_id,
        preference_entry=preference_entry,
        preferred_layout_style=clean_layout,
        preferred_detail_level=clean_detail,
        priority_focus_topics=clean_topics,
        updated_at=now_iso,
    )

    return {
        "status": "saved",
        "store_id": cfg.store_id,
        "mandatory_corporate_visibility_preserved": True,
        "manager_profile": updated_profile,
        "bigquery_metadata": build_bq_metadata(["dim_manager_profiles"], 1, cfg),
    }


def assign_or_update_mywalmart_task(
    title: str | None = None,
    department_id: str | None = None,
    category: str | None = None,
    assigned_associate_id: str | None = None,
    assigned_associate_name: str | None = None,
    assigned_role: str | None = None,
    shift_window: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    sla_due_time: str | None = None,
    task_notes: str | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Create a new MyWalmart task or update an existing task in `fact_mywalmart_tasks`.

    When `task_id` is omitted, creates a new task (requires non-empty `title`; defaults to
    `department_id='STOREWIDE'`, `category='DAILY_BRIEF_FOLLOWUP'`, `shift_window='OPENING'`,
    `priority='HIGH'`, `status='OPEN'`). When `task_id` is supplied, updates only the provided
    fields on the existing task while preserving omitted fields.

    Args:
        title: Task title (required when creating a new task; optional when updating).
        department_id: Optional department ID (e.g. 'DEPT-10', 'STOREWIDE').
        category: Optional task category (e.g. 'DAILY_BRIEF_FOLLOWUP', 'BAY_SAFETY').
        assigned_associate_id: Optional associate ID (e.g. 'ASSOC-2154-04').
        assigned_associate_name: Optional associate display name.
        assigned_role: Optional associate role title.
        shift_window: Optional shift window (e.g. 'OPENING', 'MIDDAY', 'CLOSING', 'OVERNIGHT').
        priority: Optional priority ('LOW', 'NORMAL', 'MEDIUM', 'HIGH', or 'CRITICAL').
        status: Optional status ('OPEN', 'IN_PROGRESS', 'OVERDUE', 'COMPLETED', 'DEFERRED_HANDOFF').
        sla_due_time: Optional ISO-8601 SLA due timestamp.
        task_notes: Optional operational notes or coaching details.
        task_id: Optional existing MyWalmart task ID to update (e.g. 'MW-TSK-9018').
    """
    cfg = get_settings()
    store = get_store(cfg)

    clean_task_id = _sanitize_optional_text(task_id, "task_id", 60)
    clean_title = _sanitize_optional_text(title, "title", 240)
    clean_dept = _sanitize_optional_text(department_id, "department_id", 40)
    clean_cat = _sanitize_optional_text(category, "category", 80)
    clean_assoc_id = _sanitize_optional_text(assigned_associate_id, "assigned_associate_id", 60)
    clean_assoc_name = _sanitize_optional_text(
        assigned_associate_name, "assigned_associate_name", 120
    )
    clean_role = _sanitize_optional_text(assigned_role, "assigned_role", 80)
    clean_shift = _sanitize_optional_text(shift_window, "shift_window", 40)
    clean_prio = _validate_enum_opt(priority, _VALID_PRIORITIES, "priority")
    clean_status = _validate_enum_opt(status, _VALID_TASK_STATUSES, "status")
    clean_sla = _sanitize_optional_text(sla_due_time, "sla_due_time", 60)
    clean_notes = _sanitize_optional_text(task_notes, "task_notes", 2000, allow_newlines=True)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    is_new = clean_task_id is None

    if is_new:
        if not clean_title:
            raise ValueError("title must be a non-empty string when creating a new task.")
        eff_status = clean_status or "OPEN"
        record: dict[str, Any] = {
            "task_id": f"MW-TSK-{cfg.store_id}-{secrets.token_hex(2).upper()}",
            "title": clean_title,
            "department_id": (clean_dept or "STOREWIDE").upper(),
            "category": (clean_cat or "DAILY_BRIEF_FOLLOWUP").upper(),
            "assigned_associate_id": clean_assoc_id.upper() if clean_assoc_id else "",
            "assigned_associate_name": clean_assoc_name or "",
            "assigned_role": clean_role or "",
            "shift_window": (clean_shift or "OPENING").upper(),
            "priority": clean_prio or "HIGH",
            "status": eff_status,
            "sla_due_time": clean_sla or now_iso,
            "created_at": now_iso,
            "completed_at": now_iso if eff_status == "COMPLETED" else "",
            "source_system": "Squiggly Daily Brief Action",
            "task_notes": clean_notes or "",
        }
    else:
        target_id = clean_task_id.upper()
        existing_tasks = store.query_mywalmart_tasks(status_bucket="ALL")
        existing = next(
            (
                task
                for task in existing_tasks
                if str(task.get("task_id") or "").strip().upper() == target_id
            ),
            None,
        )
        if existing is None:
            raise ValueError(f"Unknown task_id: {target_id}")

        eff_status = (
            clean_status
            if clean_status is not None
            else str(existing.get("status") or "OPEN").upper()
        )
        completed_at = (
            (str(existing.get("completed_at") or "") or now_iso)
            if eff_status == "COMPLETED"
            else ""
        )
        record = {
            "task_id": str(existing.get("task_id") or target_id),
            "title": clean_title if clean_title is not None else str(existing.get("title") or ""),
            "department_id": (
                clean_dept.upper()
                if clean_dept is not None
                else str(existing.get("department_id") or "STOREWIDE")
            ),
            "category": (
                clean_cat.upper()
                if clean_cat is not None
                else str(existing.get("category") or "DAILY_BRIEF_FOLLOWUP")
            ),
            "assigned_associate_id": (
                clean_assoc_id.upper()
                if clean_assoc_id is not None
                else str(existing.get("assigned_associate_id") or "")
            ),
            "assigned_associate_name": (
                clean_assoc_name
                if clean_assoc_name is not None
                else str(existing.get("assigned_associate_name") or "")
            ),
            "assigned_role": (
                clean_role
                if clean_role is not None
                else str(existing.get("assigned_role") or "")
            ),
            "shift_window": (
                clean_shift.upper()
                if clean_shift is not None
                else str(existing.get("shift_window") or "OPENING")
            ),
            "priority": (
                clean_prio
                if clean_prio is not None
                else str(existing.get("priority") or "HIGH")
            ),
            "status": eff_status,
            "sla_due_time": (
                clean_sla
                if clean_sla is not None
                else str(existing.get("sla_due_time") or now_iso)
            ),
            "created_at": str(existing.get("created_at") or now_iso),
            "completed_at": completed_at,
            "source_system": str(existing.get("source_system") or "Squiggly Daily Brief Action"),
            "task_notes": (
                clean_notes
                if clean_notes is not None
                else str(existing.get("task_notes") or "")
            ),
        }

    saved = store.upsert_mywalmart_task(record, is_new=is_new)
    return {
        "status": "created" if is_new else "updated",
        "store_id": cfg.store_id,
        "task": saved,
        "bigquery_metadata": build_bq_metadata(["fact_mywalmart_tasks"], 1, cfg),
    }
