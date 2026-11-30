"""BigQuery parameterized query & DML mixin for PRD 2001 Field Manager Daily Brief tables."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from walmart_ops_mcp.data.date_shift import shift_iso_dates_in_text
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


class BigQueryBriefQueriesMixin:
    """Mixin adding BigQuery Daily Brief queries and DML updates."""

    if TYPE_CHECKING:
        def _table(self, name: str) -> str: ...
        def _run_query(self, sql: str, params: list[Any]) -> list[dict[str, Any]]: ...

    def query_manager_profiles(
        self, *, manager_id: str | None = None, query: str = ""
    ) -> list[dict[str, Any]]:
        """Query Store #2154 manager profiles and brief personalization metadata."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if manager_id and manager_id.strip():
            clauses.append("UPPER(manager_id) = @manager_id")
            params.append(bigquery.ScalarQueryParameter("manager_id", "STRING", manager_id.strip().upper()))
        if query and query.strip():
            clauses.append(
                "(UPPER(manager_id) LIKE @q OR UPPER(manager_name) LIKE @q OR UPPER(role_title) LIKE @q "
                "OR UPPER(owned_departments) LIKE @q OR UPPER(owned_divisions) LIKE @q)"
            )
            params.append(bigquery.ScalarQueryParameter("q", "STRING", f"%{escape_like(query.strip().upper())}%"))
        sql = f"SELECT * FROM {self._table('dim_manager_profiles')} WHERE {' AND '.join(clauses)} ORDER BY manager_id ASC"
        return self._run_query(sql, params)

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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clean_id = (manager_id or "").strip().upper()
        if not clean_id:
            raise ValueError(f"Unknown manager_id: {manager_id}")
        table = self._table("dim_manager_profiles")
        rows = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(manager_id) = @manager_id",
            [bigquery.ScalarQueryParameter("manager_id", "STRING", clean_id)],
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
        prefs_json = json.dumps(prefs)
        set_clauses = [
            "learned_preferences_json = @learned_preferences_json",
            "personalization_maturity = @personalization_maturity",
            "updated_at = @updated_at",
        ]
        params: list[Any] = [
            bigquery.ScalarQueryParameter("manager_id", "STRING", clean_id),
            bigquery.ScalarQueryParameter("learned_preferences_json", "STRING", prefs_json),
            bigquery.ScalarQueryParameter("personalization_maturity", "STRING", new_maturity),
            bigquery.ScalarQueryParameter("updated_at", "STRING", updated_at),
        ]
        updated_record = dict(existing)
        updated_record["learned_preferences_json"] = prefs_json
        updated_record["personalization_maturity"] = new_maturity
        updated_record["updated_at"] = updated_at
        if preferred_layout_style is not None:
            set_clauses.append("preferred_layout_style = @preferred_layout_style")
            params.append(bigquery.ScalarQueryParameter("preferred_layout_style", "STRING", preferred_layout_style))
            updated_record["preferred_layout_style"] = preferred_layout_style
        if preferred_detail_level is not None:
            set_clauses.append("preferred_detail_level = @preferred_detail_level")
            params.append(bigquery.ScalarQueryParameter("preferred_detail_level", "STRING", preferred_detail_level))
            updated_record["preferred_detail_level"] = preferred_detail_level
        if priority_focus_topics is not None:
            set_clauses.append("priority_focus_topics = @priority_focus_topics")
            params.append(bigquery.ScalarQueryParameter("priority_focus_topics", "STRING", priority_focus_topics))
            updated_record["priority_focus_topics"] = priority_focus_topics
        self._run_query(
            f"UPDATE {table} SET {', '.join(set_clauses)} WHERE UPPER(manager_id) = @manager_id",
            params,
        )
        refreshed = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(manager_id) = @manager_id",
            [bigquery.ScalarQueryParameter("manager_id", "STRING", clean_id)],
        )
        return refreshed[0] if refreshed else updated_record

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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if department_id and department_id.strip():
            clauses.append("UPPER(IFNULL(department_id, '')) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if visibility_tier and visibility_tier.strip():
            clauses.append("UPPER(visibility_tier) = @visibility_tier")
            params.append(bigquery.ScalarQueryParameter("visibility_tier", "STRING", visibility_tier.strip().upper()))
        if category and category.strip():
            clauses.append("UPPER(category) = @category")
            params.append(bigquery.ScalarQueryParameter("category", "STRING", category.strip().upper()))
        if status and status.strip():
            clauses.append("UPPER(status) = @status")
            params.append(bigquery.ScalarQueryParameter("status", "STRING", status.strip().upper()))
        if query and query.strip():
            clauses.append(
                "(UPPER(amp_id) LIKE @q OR UPPER(title) LIKE @q OR UPPER(source_org) LIKE @q "
                "OR UPPER(target_roles) LIKE @q OR UPPER(summary_text) LIKE @q "
                "OR UPPER(action_required_text) LIKE @q)"
            )
            params.append(bigquery.ScalarQueryParameter("q", "STRING", f"%{escape_like(query.strip().upper())}%"))
        sql = (
            f"SELECT * FROM {self._table('fact_amp_communications')} WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE WHEN UPPER(visibility_tier) = 'MANDATORY_CORPORATE' THEN 0 ELSE 1 END, "
            "effective_date DESC, amp_id ASC"
        )
        return self._run_query(sql, params)

    def query_teams_messages(
        self,
        *,
        channel_or_recipient: str | None = None,
        department_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Query recent Microsoft Teams store channel and direct messages."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        safe_limit = max(1, min(int(limit), 100))
        clauses, params = ["1 = 1"], []
        if channel_or_recipient and channel_or_recipient.strip():
            clauses.append("UPPER(recipient_or_channel) LIKE @channel")
            params.append(
                bigquery.ScalarQueryParameter("channel", "STRING", f"%{escape_like(channel_or_recipient.strip().upper())}%")
            )
        if department_id and department_id.strip():
            clauses.append("UPPER(IFNULL(related_department_id, '')) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        params.append(bigquery.ScalarQueryParameter("limit", "INT64", safe_limit))
        sql = (
            f"SELECT * FROM {self._table('fact_teams_messages')} WHERE {' AND '.join(clauses)} "
            "ORDER BY sent_at DESC, message_id DESC LIMIT @limit"
        )
        return self._run_query(sql, params)

    def query_calendar_events(
        self,
        *,
        event_date: str | None = None,
        event_type: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query store calendar huddles, market walks, vendor service windows, and community events."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if event_date and event_date.strip():
            delta = self._get_bq_date_delta() if hasattr(self, "_get_bq_date_delta") else 0
            bq_date = shift_iso_dates_in_text(event_date.strip(), -delta) if delta else event_date.strip()
            clauses.append("event_date = @event_date")
            params.append(bigquery.ScalarQueryParameter("event_date", "STRING", bq_date))
        if event_type and event_type.strip():
            clauses.append("UPPER(event_type) = @event_type")
            params.append(bigquery.ScalarQueryParameter("event_type", "STRING", event_type.strip().upper()))
        if department_id and department_id.strip():
            clauses.append("UPPER(IFNULL(department_id, '')) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        sql = (
            f"SELECT * FROM {self._table('fact_store_calendar_events')} WHERE {' AND '.join(clauses)} "
            "ORDER BY event_date ASC, start_time ASC, event_id ASC"
        )
        return self._run_query(sql, params)

    def query_external_signals(
        self,
        *,
        signal_type: str | None = None,
        severity: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query weather, local traffic, competitor, and community external signals."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if signal_type and signal_type.strip():
            clauses.append("UPPER(signal_type) = @signal_type")
            params.append(bigquery.ScalarQueryParameter("signal_type", "STRING", signal_type.strip().upper()))
        if severity and severity.strip():
            clauses.append("UPPER(severity) = @severity")
            params.append(bigquery.ScalarQueryParameter("severity", "STRING", severity.strip().upper()))
        if department_id and department_id.strip():
            clauses.append("UPPER(affected_departments) LIKE @dept_like")
            params.append(
                bigquery.ScalarQueryParameter("dept_like", "STRING", f"%{escape_like(department_id.strip().upper())}%")
            )
        sql = (
            f"SELECT * FROM {self._table('fact_external_signals')} WHERE {' AND '.join(clauses)} "
            "ORDER BY CASE UPPER(severity) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 "
            "WHEN 'MEDIUM' THEN 2 ELSE 3 END, signal_id ASC"
        )
        return self._run_query(sql, params)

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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if channel and channel.strip():
            clauses.append("UPPER(channel) = @channel")
            params.append(bigquery.ScalarQueryParameter("channel", "STRING", channel.strip().upper()))
        if sentiment and sentiment.strip():
            clauses.append("UPPER(sentiment) = @sentiment")
            params.append(bigquery.ScalarQueryParameter("sentiment", "STRING", sentiment.strip().upper()))
        if max_rating is not None:
            clauses.append("star_rating <= @max_rating")
            params.append(bigquery.ScalarQueryParameter("max_rating", "INT64", int(max_rating)))
        if query and query.strip():
            clauses.append(
                "(UPPER(feedback_id) LIKE @q OR UPPER(topic_tag) LIKE @q "
                "OR UPPER(IFNULL(related_sku_id, '')) LIKE @q "
                "OR UPPER(customer_verbatim) LIKE @q OR UPPER(resolution_status) LIKE @q)"
            )
            params.append(bigquery.ScalarQueryParameter("q", "STRING", f"%{escape_like(query.strip().upper())}%"))
        sql = (
            f"SELECT * FROM {self._table('fact_customer_feedback')} WHERE {' AND '.join(clauses)} "
            "ORDER BY submitted_at DESC, feedback_id ASC"
        )
        return self._run_query(sql, params)

    def upsert_mywalmart_task(self, record: dict[str, Any], *, is_new: bool) -> dict[str, Any]:
        """Insert a new MyWalmart task or update an existing task by task_id."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        table = self._table("fact_mywalmart_tasks")
        if is_new:
            cols = TABLE_COLUMNS["fact_mywalmart_tasks"]
            placeholders = ", ".join(f"@{c}" for c in cols)
            params = [bigquery.ScalarQueryParameter(c, "STRING", record.get(c)) for c in cols]
            self._run_query(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})",
                params,
            )
            return dict(record)
        raw_task_id = str(record.get("task_id") or "").strip()
        clean_task_id = raw_task_id.upper()
        if not clean_task_id:
            raise ValueError("task_id is required to update an existing MyWalmart task.")
        rows = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(task_id) = @task_id",
            [bigquery.ScalarQueryParameter("task_id", "STRING", clean_task_id)],
        )
        if not rows:
            raise ValueError(f"Unknown task_id: {raw_task_id}")
        existing = rows[0]
        merged = dict(existing)
        params = [bigquery.ScalarQueryParameter("task_id", "STRING", clean_task_id)]
        for col in _MYWALMART_UPDATE_COLS:
            val = record[col] if record.get(col) is not None else existing.get(col)
            merged[col] = val
            params.append(bigquery.ScalarQueryParameter(col, "STRING", val))
        self._run_query(
            f"UPDATE {table} SET title=@title, department_id=@department_id, category=@category, "
            "assigned_associate_id=@assigned_associate_id, assigned_associate_name=@assigned_associate_name, "
            "assigned_role=@assigned_role, shift_window=@shift_window, priority=@priority, status=@status, "
            "sla_due_time=@sla_due_time, completed_at=@completed_at, source_system=@source_system, "
            "task_notes=@task_notes WHERE UPPER(task_id) = @task_id",
            params,
        )
        refreshed = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(task_id) = @task_id",
            [bigquery.ScalarQueryParameter("task_id", "STRING", clean_task_id)],
        )
        return refreshed[0] if refreshed else merged

    def update_sku_price(self, sku_id: str, new_price_usd: float) -> dict[str, Any] | None:
        """Update retail_price_usd for a matching SKU in dim_skus."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clean_id = (sku_id or "").strip().upper()
        if not clean_id:
            return None
        table = self._table("dim_skus")
        rows = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(sku_id) = @sku_id",
            [bigquery.ScalarQueryParameter("sku_id", "STRING", clean_id)],
        )
        if not rows:
            return None
        rounded = round(float(new_price_usd), 2)
        self._run_query(
            f"UPDATE {table} SET retail_price_usd = @price WHERE UPPER(sku_id) = @sku_id",
            [
                bigquery.ScalarQueryParameter("price", "FLOAT64", rounded),
                bigquery.ScalarQueryParameter("sku_id", "STRING", clean_id),
            ],
        )
        updated = dict(rows[0])
        updated["retail_price_usd"] = rounded
        return updated

    def increment_sku_in_transit(self, sku_id: str, add_qty: int) -> dict[str, Any] | None:
        """Increment in_transit_qty for a matching SKU in dim_skus."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clean_id = (sku_id or "").strip().upper()
        if not clean_id:
            return None
        table = self._table("dim_skus")
        rows = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(sku_id) = @sku_id",
            [bigquery.ScalarQueryParameter("sku_id", "STRING", clean_id)],
        )
        if not rows:
            return None
        new_qty = int(rows[0].get("in_transit_qty") or 0) + int(add_qty)
        self._run_query(
            f"UPDATE {table} SET in_transit_qty = @qty WHERE UPPER(sku_id) = @sku_id",
            [
                bigquery.ScalarQueryParameter("qty", "INT64", new_qty),
                bigquery.ScalarQueryParameter("sku_id", "STRING", clean_id),
            ],
        )
        updated = dict(rows[0])
        updated["in_transit_qty"] = new_qty
        return updated

    def update_associate_break_status(
        self, associate_id: str, attendance_status: str, shift_note_append: str
    ) -> dict[str, Any] | None:
        """Update an associate's attendance_status and shift_note in fact_associate_schedules."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clean_id = (associate_id or "").strip().upper()
        if not clean_id:
            return None
        table = self._table("fact_associate_schedules")
        rows = self._run_query(
            f"SELECT * FROM {table} WHERE UPPER(associate_id) = @assoc_id",
            [bigquery.ScalarQueryParameter("assoc_id", "STRING", clean_id)],
        )
        if not rows:
            return None
        prev_note = str(rows[0].get("shift_note") or "").strip()
        combined_note = (
            f"{prev_note} | {shift_note_append}" if prev_note else shift_note_append
        )[:500]
        self._run_query(
            f"UPDATE {table} SET attendance_status = @att, shift_note = @note WHERE UPPER(associate_id) = @assoc_id",
            [
                bigquery.ScalarQueryParameter("att", "STRING", attendance_status),
                bigquery.ScalarQueryParameter("note", "STRING", combined_note),
                bigquery.ScalarQueryParameter("assoc_id", "STRING", clean_id),
            ],
        )
        updated = dict(rows[0])
        updated["attendance_status"] = attendance_status
        updated["shift_note"] = combined_note
        return updated

    def upsert_associate_schedule(
        self, record: dict[str, Any], *, is_new: bool
    ) -> dict[str, Any]:
        """Insert or update an associate shift row in BigQuery fact_associate_schedules."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        table = self._table("fact_associate_schedules")
        cols = TABLE_COLUMNS["fact_associate_schedules"]
        float_cols = {"scheduled_hours", "wtd_worked_hours"}
        params = [
            bigquery.ScalarQueryParameter(c, "FLOAT64" if c in float_cols else "STRING", float(record[c]) if c in float_cols else record.get(c))
            for c in cols
        ]
        if is_new:
            self._run_query(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(f'@{c}' for c in cols)})",
                params,
            )
        else:
            set_sql = ", ".join(f"{c} = @{c}" for c in cols if c != "associate_id")
            self._run_query(f"UPDATE {table} SET {set_sql} WHERE UPPER(associate_id) = UPPER(@associate_id)", params)
        return dict(record)

    def delete_associate_schedule(self, associate_id: str) -> dict[str, Any] | None:
        """Delete an associate shift row from BigQuery fact_associate_schedules."""
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clean_id = (associate_id or "").strip().upper()
        if not clean_id:
            return None
        table = self._table("fact_associate_schedules")
        p = [bigquery.ScalarQueryParameter("assoc_id", "STRING", clean_id)]
        rows = self._run_query(f"SELECT * FROM {table} WHERE UPPER(associate_id) = @assoc_id", p)
        if not rows:
            return None
        self._run_query(f"DELETE FROM {table} WHERE UPPER(associate_id) = @assoc_id", p)
        return dict(rows[0])
