"""Warehouse table catalog, column contracts, and safe query/ranking helpers."""

from __future__ import annotations

from typing import Any

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "fact_department_performance",
        "fact_hourly_store_pulse",
        "fact_associate_schedules",
        "dim_skus",
        "sku_relationship_graph",
        "fact_inbound_trucks",
        "fact_truck_manifest_lines",
        "fact_mywalmart_tasks",
        "fact_shift_handoff_notes",
        "dim_one_walmart_kb",
        "fact_teams_messages",
        "fact_amp_communications",
        "fact_store_calendar_events",
        "fact_external_signals",
        "fact_customer_feedback",
        "dim_manager_profiles",
    }
)

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "fact_department_performance": (
        "department_id", "department_name", "division", "coach_name",
        "team_lead_name", "shift_date", "sales_plan_usd", "sales_actual_usd",
        "cogs_usd", "budgeted_ops_labor_usd", "actual_ops_labor_usd",
        "markdown_cvp_usd", "transactions_count", "osca_checks_total",
        "osca_in_stock_count", "opd_ordered_units", "opd_first_time_picked_units",
        "avg_service_wait_minutes", "active_bays_or_lanes", "total_bays_or_lanes",
        "scheduled_appointments", "operational_driver_note",
        "prior_day_sales_usd", "prior_day_transactions_count",
        "prior_day_osca_checks_total", "prior_day_osca_in_stock_count",
        "prior_day_opd_ordered_units", "prior_day_opd_first_time_picked_units",
        "prior_day_avg_wait_minutes", "prior_day_markdown_cvp_usd",
        "wtd_sales_plan_usd", "wtd_sales_actual_usd",
    ),
    "fact_hourly_store_pulse": (
        "department_id", "hour_slot", "hour_order", "sales_usd",
        "customer_count", "avg_wait_minutes", "open_tasks_snapshot",
    ),
    "fact_associate_schedules": (
        "associate_id", "win_number", "full_name", "role_title",
        "home_department_id", "shift_date", "scheduled_start", "scheduled_end",
        "scheduled_hours", "wtd_worked_hours", "attendance_status",
        "certifications", "current_assigned_zone", "teams_handle", "shift_note",
    ),
    "dim_skus": (
        "sku_id", "wm_item_number", "upc", "product_name", "brand",
        "department_id", "division", "subcategory", "spec_detail",
        "unit_cost_usd", "retail_price_usd", "on_hand_qty", "sales_floor_qty",
        "backroom_bin_code", "backroom_qty", "reserved_appointment_qty",
        "in_transit_qty", "daily_velocity_units",
    ),
    "sku_relationship_graph": (
        "source_sku_id", "relation_type", "target_sku_id", "rationale",
    ),
    "fact_inbound_trucks": (
        "trailer_id", "carrier", "origin_dc", "freight_type", "dock_door",
        "scheduled_arrival", "actual_or_eta_arrival", "unload_status",
        "seal_number", "total_pallets", "total_cases", "priority_note",
    ),
    "fact_truck_manifest_lines": (
        "trailer_id", "line_number", "sku_id", "product_name",
        "department_id", "pallet_id", "cases_qty", "units_qty",
        "staging_priority",
    ),
    "fact_mywalmart_tasks": (
        "task_id", "title", "department_id", "category",
        "assigned_associate_id", "assigned_associate_name", "assigned_role",
        "shift_window", "priority", "status", "sla_due_time",
        "created_at", "completed_at", "source_system", "task_notes",
    ),
    "fact_shift_handoff_notes": (
        "handoff_id", "shift_date", "created_at", "from_shift", "to_shift",
        "author_name", "author_role", "department_id", "priority_level",
        "summary_notes", "unresolved_task_ids", "acknowledged_by",
    ),
    "dim_one_walmart_kb": (
        "doc_id", "title", "doc_type", "category", "department_id",
        "effective_date", "summary", "policy_rules_text", "escalation_owner_role",
    ),
    "fact_teams_messages": (
        "message_id", "sent_at", "sender_name", "recipient_or_channel",
        "urgency", "related_department_id", "linked_task_id",
        "message_body", "delivery_status",
    ),
    "fact_amp_communications": (
        "amp_id", "title", "category", "source_org", "target_roles",
        "department_id", "priority", "visibility_tier", "effective_date",
        "due_date", "status", "summary_text", "action_required_text",
    ),
    "fact_store_calendar_events": (
        "event_id", "event_date", "start_time", "end_time", "title",
        "event_type", "department_id", "organizer_name", "required_attendees",
        "location", "prep_notes",
    ),
    "fact_external_signals": (
        "signal_id", "signal_type", "severity", "effective_window",
        "headline", "affected_departments", "quantitative_indicator",
        "operational_context_note",
    ),
    "fact_customer_feedback": (
        "feedback_id", "submitted_at", "channel", "department_id",
        "star_rating", "sentiment", "topic_tag", "related_sku_id",
        "customer_ref", "customer_verbatim", "resolution_status",
    ),
    "dim_manager_profiles": (
        "manager_id", "manager_name", "role_title", "store_id", "store_name",
        "owned_divisions", "owned_departments", "default_shift_start",
        "brief_snapshot_id", "brief_generated_at", "brief_data_cutoff_at",
        "personalization_maturity", "preferred_layout_style",
        "preferred_detail_level", "priority_focus_topics",
        "learned_preferences_json", "updated_at",
    ),
}

KB_STOPWORDS: frozenset[str] = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "how", "what", "when", "where", "are", "was"}
)


def validate_table_name(table: str) -> str:
    """Validate table identifier against strict allow-list."""
    if table not in ALLOWED_TABLES:
        raise ValueError("Unsupported operational warehouse table requested.")
    return table


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user strings are matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def extract_kb_keywords(query: str) -> list[str]:
    """Split multi-word KB queries into clean keywords while preserving exact tokens."""
    raw_tokens = [tok.strip() for tok in query.strip().split() if tok.strip()]
    filtered = [t for t in raw_tokens if len(t) >= 2 and t.lower() not in KB_STOPWORDS]
    chosen = filtered if filtered else raw_tokens
    return chosen[:10]


def rank_kb_articles(rows: list[dict[str, Any]], keywords: list[str]) -> list[dict[str, Any]]:
    """Rank matched KB articles by keyword hit count without mutating row columns."""
    if not keywords or not rows:
        return rows
    lowered_kws = [kw.lower() for kw in keywords]
    scored: list[tuple[int, str, dict[str, Any]]] = []
    for row in rows:
        haystack = " ".join(
            str(row.get(col) or "")
            for col in ("doc_id", "title", "category", "department_id", "summary", "policy_rules_text")
        ).lower()
        hits = sum(1 for kw in lowered_kws if kw in haystack)
        if hits > 0:
            scored.append((hits, str(row.get("doc_id") or ""), row))
    if not scored:
        return []
    max_hits = max(s[0] for s in scored)
    min_hits = min(max_hits, max(1, (len(lowered_kws) + 1) // 2))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored if item[0] >= min_hits]
