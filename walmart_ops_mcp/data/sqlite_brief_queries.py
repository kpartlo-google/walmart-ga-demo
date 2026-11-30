"""SQLite parameterized query & write mixin for PRD 2001 Field Manager Daily Brief tables."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Sequence

from walmart_ops_mcp.data.warehouse_catalog import TABLE_COLUMNS, escape_like

_MYWALMART_UPDATE_COLS: tuple[str, ...] = (
    "title",
    "department_id",
    "category",
    "assigned_associate_id",
    "assigned_associate_name",
    "assigned_role",
    "shift_window",
    "priority",
    "status",
    "sla_due_time",
    "completed_at",
    "source_system",
    "task_notes",
)


def _parse_preferences_json(raw: Any) -> list[Any]:
    """Decode learned_preferences_json safely into a list."""
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, list):
                return loaded
        except json.JSONDecodeError:
            return []
    return []


def _compute_personalization_maturity(current: Any, pref_count: int) -> str:
    """Advance manager personalization maturity along DEFAULT_NEW_MANAGER -> GROWING -> ESTABLISHED."""
    normalized = str(current or "").strip().upper()
    if normalized == "DEFAULT_NEW_MANAGER":
        return "GROWING"
    if normalized == "GROWING" and pref_count >= 3:
        return "ESTABLISHED"
    return str(current or "DEFAULT_NEW_MANAGER")


class SQLiteBriefQueriesMixin:
    """Mixin adding Daily Brief signal, feedback, calendar, AMP, profile & task upsert queries."""

    if TYPE_CHECKING:
        _lock: Any

        def _query_rows(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]: ...
        def _exec_write(self, sql: str, params: Sequence[Any]) -> None: ...

    def query_manager_profiles(
        self, *, manager_id: str | None = None, query: str = ""
    ) -> list[dict[str, Any]]:
        """Query Store #2154 manager profiles and brief personalization metadata."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if manager_id and manager_id.strip():
            clauses.append("UPPER(manager_id) = ?")
            params.append(manager_id.strip().upper())
        if query and query.strip():
            pat = f"%{escape_like(query.strip().upper())}%"
            clauses.append(
                "(UPPER(manager_id) LIKE ? ESCAPE '\\' OR UPPER(manager_name) LIKE ? ESCAPE '\\' "
                "OR UPPER(role_title) LIKE ? ESCAPE '\\' OR UPPER(owned_departments) LIKE ? ESCAPE '\\' "
                "OR UPPER(owned_divisions) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat] * 5)
        return self._query_rows(
            f"SELECT * FROM dim_manager_profiles WHERE {' AND '.join(clauses)} ORDER BY manager_id ASC",
            params,
        )

    def upsert_manager_preference(
        self,
        *,
        manager_id: str,
        preference_entry: dict[str, Any] | None = None,
        preferred_layout_style: str | None = None,
        preferred_detail_level: str | None = None,
        priority_focus_topics: str | None = None,
        updated_at: str,
    ) -> dict[str, Any]:
        """Update manager brief personalization preferences and advance maturity state."""
        clean_id = (manager_id or "").strip().upper()
        if not clean_id:
            raise ValueError(f"Unknown manager_id: {manager_id}")
        with self._lock:
            rows = self._query_rows(
                "SELECT * FROM dim_manager_profiles WHERE UPPER(manager_id) = ?",
                [clean_id],
            )
            if not rows:
                raise ValueError(f"Unknown manager_id: {manager_id}")
            existing = rows[0]
            prefs = _parse_preferences_json(existing.get("learned_preferences_json"))
            if preference_entry is not None:
                prefs.append(dict(preference_entry))
            if len(prefs) > 25:
                prefs = prefs[-25:]
            new_maturity = _compute_personalization_maturity(
                existing.get("personalization_maturity"), len(prefs)
            )
            set_clauses = [
                "learned_preferences_json = ?",
                "personalization_maturity = ?",
                "updated_at = ?",
            ]
            params: list[Any] = [json.dumps(prefs), new_maturity, updated_at]
            if preferred_layout_style is not None:
                set_clauses.append("preferred_layout_style = ?")
                params.append(preferred_layout_style)
            if preferred_detail_level is not None:
                set_clauses.append("preferred_detail_level = ?")
                params.append(preferred_detail_level)
            if priority_focus_topics is not None:
                set_clauses.append("priority_focus_topics = ?")
                params.append(priority_focus_topics)
            params.append(clean_id)
            self._exec_write(
                f"UPDATE dim_manager_profiles SET {', '.join(set_clauses)} WHERE UPPER(manager_id) = ?",
                params,
            )
            updated = self._query_rows(
                "SELECT * FROM dim_manager_profiles WHERE UPPER(manager_id) = ?",
                [clean_id],
            )
            return updated[0]

    def query_amp_communications(
        self,
        *,
        department_id: str | None = None,
        visibility_tier: str | None = None,
        category: str | None = None,
        status: str | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]:
        """Query Store #2154 AMP corporate and divisional communications."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if department_id and department_id.strip():
            clauses.append("UPPER(COALESCE(department_id, '')) = ?")
            params.append(department_id.strip().upper())
        if visibility_tier and visibility_tier.strip():
            clauses.append("UPPER(visibility_tier) = ?")
            params.append(visibility_tier.strip().upper())
        if category and category.strip():
            clauses.append("UPPER(category) = ?")
            params.append(category.strip().upper())
        if status and status.strip():
            clauses.append("UPPER(status) = ?")
            params.append(status.strip().upper())
        if query and query.strip():
            pat = f"%{escape_like(query.strip().upper())}%"
            clauses.append(
                "(UPPER(amp_id) LIKE ? ESCAPE '\\' OR UPPER(title) LIKE ? ESCAPE '\\' "
                "OR UPPER(source_org) LIKE ? ESCAPE '\\' OR UPPER(target_roles) LIKE ? ESCAPE '\\' "
                "OR UPPER(summary_text) LIKE ? ESCAPE '\\' OR UPPER(action_required_text) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat] * 6)
        return self._query_rows(
            f"SELECT * FROM fact_amp_communications WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE WHEN UPPER(visibility_tier) = 'MANDATORY_CORPORATE' THEN 0 ELSE 1 END, "
            "effective_date DESC, amp_id ASC",
            params,
        )

    def query_teams_messages(
        self,
        *,
        channel_or_recipient: str | None = None,
        department_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Query recent Microsoft Teams store channel and direct messages."""
        safe_limit = max(1, min(int(limit), 100))
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if channel_or_recipient and channel_or_recipient.strip():
            clauses.append("UPPER(recipient_or_channel) LIKE ? ESCAPE '\\'")
            params.append(f"%{escape_like(channel_or_recipient.strip().upper())}%")
        if department_id and department_id.strip():
            clauses.append("UPPER(COALESCE(related_department_id, '')) = ?")
            params.append(department_id.strip().upper())
        params.append(safe_limit)
        return self._query_rows(
            f"SELECT * FROM fact_teams_messages WHERE {' AND '.join(clauses)} "
            "ORDER BY sent_at DESC, message_id DESC LIMIT ?",
            params,
        )

    def query_calendar_events(
        self,
        *,
        event_date: str | None = None,
        event_type: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query store calendar huddles, market walks, vendor service windows, and community events."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if event_date and event_date.strip():
            clauses.append("event_date = ?")
            params.append(event_date.strip())
        if event_type and event_type.strip():
            clauses.append("UPPER(event_type) = ?")
            params.append(event_type.strip().upper())
        if department_id and department_id.strip():
            clauses.append("UPPER(COALESCE(department_id, '')) = ?")
            params.append(department_id.strip().upper())
        return self._query_rows(
            f"SELECT * FROM fact_store_calendar_events WHERE {' AND '.join(clauses)} "
            "ORDER BY event_date ASC, start_time ASC, event_id ASC",
            params,
        )

    def query_external_signals(
        self,
        *,
        signal_type: str | None = None,
        severity: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query weather, local traffic, competitor, and community external signals."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if signal_type and signal_type.strip():
            clauses.append("UPPER(signal_type) = ?")
            params.append(signal_type.strip().upper())
        if severity and severity.strip():
            clauses.append("UPPER(severity) = ?")
            params.append(severity.strip().upper())
        if department_id and department_id.strip():
            clauses.append("UPPER(affected_departments) LIKE ? ESCAPE '\\'")
            params.append(f"%{escape_like(department_id.strip().upper())}%")
        return self._query_rows(
            f"SELECT * FROM fact_external_signals WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE UPPER(severity) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 "
            "WHEN 'MEDIUM' THEN 2 ELSE 3 END, signal_id ASC",
            params,
        )

    def query_customer_feedback(
        self,
        *,
        department_id: str | None = None,
        channel: str | None = None,
        sentiment: str | None = None,
        max_rating: int | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]:
        """Query customer 5-Star, ACC, and receipt surveys by department, sentiment, or rating."""
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = ?")
            params.append(department_id.strip().upper())
        if channel and channel.strip():
            clauses.append("UPPER(channel) = ?")
            params.append(channel.strip().upper())
        if sentiment and sentiment.strip():
            clauses.append("UPPER(sentiment) = ?")
            params.append(sentiment.strip().upper())
        if max_rating is not None:
            clauses.append("star_rating <= ?")
            params.append(int(max_rating))
        if query and query.strip():
            pat = f"%{escape_like(query.strip().upper())}%"
            clauses.append(
                "(UPPER(feedback_id) LIKE ? ESCAPE '\\' OR UPPER(topic_tag) LIKE ? ESCAPE '\\' "
                "OR UPPER(COALESCE(related_sku_id, '')) LIKE ? ESCAPE '\\' "
                "OR UPPER(customer_verbatim) LIKE ? ESCAPE '\\' OR UPPER(resolution_status) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat] * 5)
        return self._query_rows(
            f"SELECT * FROM fact_customer_feedback WHERE {' AND '.join(clauses)} "
            "ORDER BY submitted_at DESC, feedback_id ASC",
            params,
        )

    def upsert_mywalmart_task(self, record: dict[str, Any], *, is_new: bool) -> dict[str, Any]:
        """Insert a new MyWalmart task or update an existing task by task_id."""
        if is_new:
            cols = TABLE_COLUMNS["fact_mywalmart_tasks"]
            placeholders = ", ".join("?" for _ in cols)
            self._exec_write(
                f"INSERT INTO fact_mywalmart_tasks ({', '.join(cols)}) VALUES ({placeholders})",
                [record.get(c) for c in cols],
            )
            return dict(record)
        raw_task_id = str(record.get("task_id") or "").strip()
        clean_task_id = raw_task_id.upper()
        if not clean_task_id:
            raise ValueError("task_id is required to update an existing MyWalmart task.")
        with self._lock:
            rows = self._query_rows(
                "SELECT * FROM fact_mywalmart_tasks WHERE UPPER(task_id) = ?",
                [clean_task_id],
            )
            if not rows:
                raise ValueError(f"Unknown task_id: {raw_task_id}")
            existing = rows[0]
            values = [
                record[col] if record.get(col) is not None else existing.get(col)
                for col in _MYWALMART_UPDATE_COLS
            ]
            values.append(clean_task_id)
            self._exec_write(
                "UPDATE fact_mywalmart_tasks SET title=?, department_id=?, category=?, "
                "assigned_associate_id=?, assigned_associate_name=?, assigned_role=?, "
                "shift_window=?, priority=?, status=?, sla_due_time=?, completed_at=?, "
                "source_system=?, task_notes=? WHERE UPPER(task_id) = ?",
                values,
            )
            updated = self._query_rows(
                "SELECT * FROM fact_mywalmart_tasks WHERE UPPER(task_id) = ?",
                [clean_task_id],
            )
            return updated[0]

    def update_sku_price(self, sku_id: str, new_price_usd: float) -> dict[str, Any] | None:
        """Update retail_price_usd for a matching SKU in dim_skus."""
        clean_id = (sku_id or "").strip().upper()
        if not clean_id:
            return None
        with self._lock:
            rows = self._query_rows("SELECT * FROM dim_skus WHERE UPPER(sku_id) = ?", [clean_id])
            if not rows:
                return None
            self._exec_write(
                "UPDATE dim_skus SET retail_price_usd = ? WHERE UPPER(sku_id) = ?",
                [round(float(new_price_usd), 2), clean_id],
            )
            updated = self._query_rows("SELECT * FROM dim_skus WHERE UPPER(sku_id) = ?", [clean_id])
            return updated[0] if updated else None

    def increment_sku_in_transit(self, sku_id: str, add_qty: int) -> dict[str, Any] | None:
        """Increment in_transit_qty for a matching SKU in dim_skus."""
        clean_id = (sku_id or "").strip().upper()
        if not clean_id:
            return None
        with self._lock:
            rows = self._query_rows("SELECT * FROM dim_skus WHERE UPPER(sku_id) = ?", [clean_id])
            if not rows:
                return None
            new_qty = int(rows[0].get("in_transit_qty") or 0) + int(add_qty)
            self._exec_write(
                "UPDATE dim_skus SET in_transit_qty = ? WHERE UPPER(sku_id) = ?",
                [new_qty, clean_id],
            )
            updated = self._query_rows("SELECT * FROM dim_skus WHERE UPPER(sku_id) = ?", [clean_id])
            return updated[0] if updated else None

    def update_associate_break_status(
        self, associate_id: str, attendance_status: str, shift_note_append: str
    ) -> dict[str, Any] | None:
        """Update an associate's attendance_status and shift_note in fact_associate_schedules."""
        clean_id = (associate_id or "").strip().upper()
        if not clean_id:
            return None
        with self._lock:
            rows = self._query_rows(
                "SELECT * FROM fact_associate_schedules WHERE UPPER(associate_id) = ?",
                [clean_id],
            )
            if not rows:
                return None
            prev_note = str(rows[0].get("shift_note") or "").strip()
            combined_note = f"{prev_note} | {shift_note_append}" if prev_note else shift_note_append
            self._exec_write(
                "UPDATE fact_associate_schedules SET attendance_status = ?, shift_note = ? WHERE UPPER(associate_id) = ?",
                [attendance_status, combined_note[:500], clean_id],
            )
            updated = self._query_rows(
                "SELECT * FROM fact_associate_schedules WHERE UPPER(associate_id) = ?",
                [clean_id],
            )
            return updated[0] if updated else None

    def upsert_associate_schedule(
        self, record: dict[str, Any], *, is_new: bool
    ) -> dict[str, Any]:
        """Insert or update an associate shift row in fact_associate_schedules."""
        cols = TABLE_COLUMNS["fact_associate_schedules"]
        with self._lock:
            if is_new:
                placeholders = ", ".join("?" for _ in cols)
                self._exec_write(
                    f"INSERT INTO fact_associate_schedules ({', '.join(cols)}) VALUES ({placeholders})",
                    [record.get(c) for c in cols],
                )
            else:
                set_cols = [c for c in cols if c != "associate_id"]
                set_sql = ", ".join(f"{c} = ?" for c in set_cols)
                self._exec_write(
                    f"UPDATE fact_associate_schedules SET {set_sql} WHERE UPPER(associate_id) = ?",
                    [record.get(c) for c in set_cols] + [str(record["associate_id"]).upper()],
                )
            rows = self._query_rows(
                "SELECT * FROM fact_associate_schedules WHERE UPPER(associate_id) = ?",
                [str(record["associate_id"]).upper()],
            )
            return rows[0] if rows else dict(record)

    def delete_associate_schedule(self, associate_id: str) -> dict[str, Any] | None:
        """Delete an associate shift row from fact_associate_schedules and return the removed row."""
        clean_id = (associate_id or "").strip().upper()
        if not clean_id:
            return None
        with self._lock:
            rows = self._query_rows(
                "SELECT * FROM fact_associate_schedules WHERE UPPER(associate_id) = ?",
                [clean_id],
            )
            if not rows:
                return None
            self._exec_write(
                "DELETE FROM fact_associate_schedules WHERE UPPER(associate_id) = ?",
                [clean_id],
            )
            return rows[0]
