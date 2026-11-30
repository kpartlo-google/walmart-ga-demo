"""SQLite DDL, seeding helper, path sandbox guard, and StoreOpsStore protocol."""

from __future__ import annotations

from datetime import date
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterable, Protocol

from walmart_ops_mcp.data.date_shift import current_store_date, shift_table_rows

from walmart_ops_mcp.data.daily_brief_signals import (
    AMP_COMMUNICATIONS,
    CUSTOMER_FEEDBACK,
    EXTERNAL_SIGNALS,
    MANAGER_PROFILES,
    STORE_CALENDAR_EVENTS,
)
from walmart_ops_mcp.data.departments_and_schedules import (
    ASSOCIATE_SCHEDULES,
    DEPARTMENT_PERFORMANCE,
    HOURLY_STORE_PULSE,
)
from walmart_ops_mcp.data.skus_and_trucks import (
    INBOUND_TRUCKS,
    SKU_CATALOG,
    SKU_RELATIONSHIPS,
    TRUCK_MANIFEST_LINES,
)
from walmart_ops_mcp.data.tasks_handoffs_kb import (
    INITIAL_TEAMS_MESSAGES,
    MYWALMART_TASKS,
    ONE_WALMART_KB,
    SHIFT_HANDOFF_NOTES,
)
from walmart_ops_mcp.data.warehouse_catalog import TABLE_COLUMNS, validate_table_name

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

SQLITE_DDL_SCRIPT = """
CREATE TABLE IF NOT EXISTS fact_department_performance (
    department_id TEXT PRIMARY KEY,
    department_name TEXT NOT NULL,
    division TEXT NOT NULL,
    coach_name TEXT NOT NULL,
    team_lead_name TEXT NOT NULL,
    shift_date TEXT NOT NULL,
    sales_plan_usd REAL NOT NULL,
    sales_actual_usd REAL NOT NULL,
    cogs_usd REAL NOT NULL,
    budgeted_ops_labor_usd REAL NOT NULL,
    actual_ops_labor_usd REAL NOT NULL,
    markdown_cvp_usd REAL NOT NULL,
    transactions_count INTEGER NOT NULL,
    osca_checks_total INTEGER NOT NULL,
    osca_in_stock_count INTEGER NOT NULL,
    opd_ordered_units INTEGER NOT NULL,
    opd_first_time_picked_units INTEGER NOT NULL,
    avg_service_wait_minutes REAL,
    active_bays_or_lanes INTEGER,
    total_bays_or_lanes INTEGER,
    scheduled_appointments INTEGER,
    operational_driver_note TEXT,
    prior_day_sales_usd REAL NOT NULL,
    prior_day_transactions_count INTEGER NOT NULL,
    prior_day_osca_checks_total INTEGER NOT NULL,
    prior_day_osca_in_stock_count INTEGER NOT NULL,
    prior_day_opd_ordered_units INTEGER NOT NULL,
    prior_day_opd_first_time_picked_units INTEGER NOT NULL,
    prior_day_avg_wait_minutes REAL,
    prior_day_markdown_cvp_usd REAL NOT NULL,
    wtd_sales_plan_usd REAL NOT NULL,
    wtd_sales_actual_usd REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_hourly_store_pulse (
    department_id TEXT NOT NULL,
    hour_slot TEXT NOT NULL,
    hour_order INTEGER NOT NULL,
    sales_usd REAL NOT NULL,
    customer_count INTEGER NOT NULL,
    avg_wait_minutes REAL,
    open_tasks_snapshot INTEGER NOT NULL,
    PRIMARY KEY (department_id, hour_order)
);
CREATE TABLE IF NOT EXISTS fact_associate_schedules (
    associate_id TEXT PRIMARY KEY,
    win_number TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role_title TEXT NOT NULL,
    home_department_id TEXT NOT NULL,
    shift_date TEXT NOT NULL,
    scheduled_start TEXT NOT NULL,
    scheduled_end TEXT NOT NULL,
    scheduled_hours REAL NOT NULL,
    wtd_worked_hours REAL NOT NULL,
    attendance_status TEXT NOT NULL,
    certifications TEXT,
    current_assigned_zone TEXT,
    teams_handle TEXT,
    shift_note TEXT
);
CREATE TABLE IF NOT EXISTS dim_skus (
    sku_id TEXT PRIMARY KEY,
    wm_item_number TEXT NOT NULL,
    upc TEXT NOT NULL,
    product_name TEXT NOT NULL,
    brand TEXT NOT NULL,
    department_id TEXT NOT NULL,
    division TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    spec_detail TEXT,
    unit_cost_usd REAL NOT NULL,
    retail_price_usd REAL NOT NULL,
    on_hand_qty INTEGER NOT NULL,
    sales_floor_qty INTEGER NOT NULL,
    backroom_bin_code TEXT,
    backroom_qty INTEGER NOT NULL,
    reserved_appointment_qty INTEGER NOT NULL,
    in_transit_qty INTEGER NOT NULL,
    daily_velocity_units REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sku_relationship_graph (
    source_sku_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    target_sku_id TEXT NOT NULL,
    rationale TEXT,
    PRIMARY KEY (source_sku_id, relation_type, target_sku_id)
);
CREATE TABLE IF NOT EXISTS fact_inbound_trucks (
    trailer_id TEXT PRIMARY KEY,
    carrier TEXT NOT NULL,
    origin_dc TEXT NOT NULL,
    freight_type TEXT NOT NULL,
    dock_door TEXT,
    scheduled_arrival TEXT NOT NULL,
    actual_or_eta_arrival TEXT,
    unload_status TEXT NOT NULL,
    seal_number TEXT,
    total_pallets INTEGER NOT NULL,
    total_cases INTEGER NOT NULL,
    priority_note TEXT
);
CREATE TABLE IF NOT EXISTS fact_truck_manifest_lines (
    trailer_id TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    sku_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    department_id TEXT NOT NULL,
    pallet_id TEXT,
    cases_qty INTEGER NOT NULL,
    units_qty INTEGER NOT NULL,
    staging_priority TEXT,
    PRIMARY KEY (trailer_id, line_number)
);
CREATE TABLE IF NOT EXISTS fact_mywalmart_tasks (
    task_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    department_id TEXT NOT NULL,
    category TEXT NOT NULL,
    assigned_associate_id TEXT,
    assigned_associate_name TEXT,
    assigned_role TEXT,
    shift_window TEXT,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    sla_due_time TEXT,
    created_at TEXT,
    completed_at TEXT,
    source_system TEXT,
    task_notes TEXT
);
CREATE TABLE IF NOT EXISTS fact_shift_handoff_notes (
    handoff_id TEXT PRIMARY KEY,
    shift_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    from_shift TEXT NOT NULL,
    to_shift TEXT NOT NULL,
    author_name TEXT NOT NULL,
    author_role TEXT NOT NULL,
    department_id TEXT NOT NULL,
    priority_level TEXT NOT NULL,
    summary_notes TEXT NOT NULL,
    unresolved_task_ids TEXT,
    acknowledged_by TEXT
);
CREATE TABLE IF NOT EXISTS dim_one_walmart_kb (
    doc_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    category TEXT NOT NULL,
    department_id TEXT,
    effective_date TEXT,
    summary TEXT NOT NULL,
    policy_rules_text TEXT NOT NULL,
    escalation_owner_role TEXT
);
CREATE TABLE IF NOT EXISTS fact_teams_messages (
    message_id TEXT PRIMARY KEY,
    sent_at TEXT NOT NULL,
    sender_name TEXT NOT NULL,
    recipient_or_channel TEXT NOT NULL,
    urgency TEXT NOT NULL,
    related_department_id TEXT,
    linked_task_id TEXT,
    message_body TEXT NOT NULL,
    delivery_status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_amp_communications (
    amp_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    source_org TEXT NOT NULL,
    target_roles TEXT NOT NULL,
    department_id TEXT,
    priority TEXT NOT NULL,
    visibility_tier TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    due_date TEXT,
    status TEXT NOT NULL,
    summary_text TEXT NOT NULL,
    action_required_text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_store_calendar_events (
    event_id TEXT PRIMARY KEY,
    event_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    title TEXT NOT NULL,
    event_type TEXT NOT NULL,
    department_id TEXT,
    organizer_name TEXT NOT NULL,
    required_attendees TEXT,
    location TEXT,
    prep_notes TEXT
);
CREATE TABLE IF NOT EXISTS fact_external_signals (
    signal_id TEXT PRIMARY KEY,
    signal_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    effective_window TEXT NOT NULL,
    headline TEXT NOT NULL,
    affected_departments TEXT NOT NULL,
    quantitative_indicator TEXT,
    operational_context_note TEXT
);
CREATE TABLE IF NOT EXISTS fact_customer_feedback (
    feedback_id TEXT PRIMARY KEY,
    submitted_at TEXT NOT NULL,
    channel TEXT NOT NULL,
    department_id TEXT NOT NULL,
    star_rating INTEGER NOT NULL,
    sentiment TEXT NOT NULL,
    topic_tag TEXT NOT NULL,
    related_sku_id TEXT,
    customer_ref TEXT,
    customer_verbatim TEXT NOT NULL,
    resolution_status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_manager_profiles (
    manager_id TEXT PRIMARY KEY,
    manager_name TEXT NOT NULL,
    role_title TEXT NOT NULL,
    store_id TEXT NOT NULL,
    store_name TEXT NOT NULL,
    owned_divisions TEXT NOT NULL,
    owned_departments TEXT NOT NULL,
    default_shift_start TEXT NOT NULL,
    brief_snapshot_id TEXT NOT NULL,
    brief_generated_at TEXT NOT NULL,
    brief_data_cutoff_at TEXT NOT NULL,
    personalization_maturity TEXT NOT NULL,
    preferred_layout_style TEXT NOT NULL,
    preferred_detail_level TEXT NOT NULL,
    priority_focus_topics TEXT,
    learned_preferences_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class StoreOpsStore(Protocol):
    """Unified interface implemented by SQLiteOpsStore and BigQueryOpsStore."""

    backend_name: str

    def query_department_performance(
        self, *, division: str | None = None, department_id: str | None = None
    ) -> list[dict[str, Any]]: ...
    def query_hourly_pulse(
        self, department_ids: list[str] | None = None
    ) -> dict[str, list[dict[str, Any]]]: ...
    def query_associate_schedules(
        self,
        *,
        department_id: str | None = None,
        attendance_status: str | None = None,
        certification: str | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]: ...
    def query_skus(
        self, *, query: str = "", department_id: str | None = None, sku_ids: list[str] | None = None
    ) -> list[dict[str, Any]]: ...
    def query_sku_relationships(self, source_sku_ids: list[str]) -> dict[str, list[dict[str, Any]]]: ...
    def query_inbound_truck_manifests(
        self,
        *,
        trailer_id: str | None = None,
        freight_type: str | None = None,
        unload_status: str | None = None,
        sku_id: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def query_mywalmart_tasks(
        self,
        *,
        status_bucket: str = "ALL",
        department_id: str | None = None,
        assigned_associate_id: str | None = None,
        shift_window: str | None = None,
        priority: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def query_shift_handoff_notes(
        self,
        *,
        shift_date: str | None = None,
        from_shift: str | None = None,
        to_shift: str | None = None,
        department_id: str | None = None,
        unresolved_only: bool = False,
    ) -> list[dict[str, Any]]: ...
    def search_one_walmart_kb(
        self,
        *,
        query: str = "",
        doc_type: str | None = None,
        department_id: str | None = None,
        doc_id: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def insert_teams_message(self, record: dict[str, Any]) -> list[dict[str, Any]]: ...
    def insert_shift_handoff_note(self, record: dict[str, Any]) -> dict[str, Any]: ...
    def query_manager_profiles(
        self, *, manager_id: str | None = None, query: str = ""
    ) -> list[dict[str, Any]]: ...
    def upsert_manager_preference(
        self,
        *,
        manager_id: str,
        preference_entry: dict[str, Any] | None = None,
        preferred_layout_style: str | None = None,
        preferred_detail_level: str | None = None,
        priority_focus_topics: str | None = None,
        updated_at: str,
    ) -> dict[str, Any]: ...
    def query_amp_communications(
        self,
        *,
        department_id: str | None = None,
        visibility_tier: str | None = None,
        category: str | None = None,
        status: str | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]: ...
    def query_teams_messages(
        self,
        *,
        channel_or_recipient: str | None = None,
        department_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]: ...
    def query_calendar_events(
        self,
        *,
        event_date: str | None = None,
        event_type: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def query_external_signals(
        self,
        *,
        signal_type: str | None = None,
        severity: str | None = None,
        department_id: str | None = None,
    ) -> list[dict[str, Any]]: ...
    def query_customer_feedback(
        self,
        *,
        department_id: str | None = None,
        channel: str | None = None,
        sentiment: str | None = None,
        max_rating: int | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]: ...
    def upsert_mywalmart_task(
        self, record: dict[str, Any], *, is_new: bool
    ) -> dict[str, Any]: ...
    def update_sku_price(self, sku_id: str, new_price_usd: float) -> dict[str, Any] | None: ...
    def increment_sku_in_transit(self, sku_id: str, add_qty: int) -> dict[str, Any] | None: ...
    def update_associate_break_status(
        self, associate_id: str, attendance_status: str, shift_note_append: str
    ) -> dict[str, Any] | None: ...
    def upsert_associate_schedule(
        self, record: dict[str, Any], *, is_new: bool
    ) -> dict[str, Any]: ...
    def delete_associate_schedule(self, associate_id: str) -> dict[str, Any] | None: ...


def resolve_sqlite_target(raw_path: str) -> str:
    """Resolve and sandbox SQLITE_PATH strictly within the project workspace."""
    cleaned = (raw_path or ":memory:").strip()
    if not cleaned or cleaned == ":memory:":
        return ":memory:"
    candidate = Path(cleaned)
    resolved = (candidate if candidate.is_absolute() else (_PROJECT_ROOT / candidate)).resolve()
    root_boundary = str(_PROJECT_ROOT.resolve()) + os.sep
    if not str(resolved).startswith(root_boundary):
        raise ValueError("SQLITE_PATH must remain within the project workspace directory.")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return str(resolved)


def _coerce_cell(val: Any) -> Any:
    if isinstance(val, (list, tuple)):
        return ",".join(str(v) for v in val)
    return val


def _seed_table(cur: sqlite3.Cursor, table: str, records: Iterable[Any]) -> None:
    safe_table = validate_table_name(table)
    cols = TABLE_COLUMNS[safe_table]
    cur.execute(f"DELETE FROM {safe_table}")
    placeholders = ", ".join("?" for _ in cols)
    sql = f"INSERT INTO {safe_table} ({', '.join(cols)}) VALUES ({placeholders})"
    batch: list[tuple[Any, ...]] = []
    for item in records:
        row_dict = item if isinstance(item, dict) else (
            item.model_dump() if hasattr(item, "model_dump") else dict(vars(item))
        )
        batch.append(tuple(_coerce_cell(row_dict.get(c)) for c in cols))
    if batch:
        cur.executemany(sql, batch)


def initialize_and_seed_sqlite(conn: sqlite3.Connection, *, target_date: date | None = None) -> None:
    """Create all 16 tables and populate Store #2154 seed rows shifted to `target_date` (default: today)."""
    resolved_date = target_date or current_store_date()
    cur = conn.cursor()
    cur.executescript(SQLITE_DDL_SCRIPT)
    existing_cols = {row[1] for row in cur.execute("PRAGMA table_info(fact_department_performance)").fetchall()}
    if "prior_day_sales_usd" not in existing_cols:
        cur.execute("DROP TABLE fact_department_performance")
        cur.executescript(SQLITE_DDL_SCRIPT)
    for table_name, records in (
        ("fact_department_performance", DEPARTMENT_PERFORMANCE),
        ("fact_hourly_store_pulse", HOURLY_STORE_PULSE),
        ("fact_associate_schedules", ASSOCIATE_SCHEDULES),
        ("dim_skus", SKU_CATALOG),
        ("sku_relationship_graph", SKU_RELATIONSHIPS),
        ("fact_inbound_trucks", INBOUND_TRUCKS),
        ("fact_truck_manifest_lines", TRUCK_MANIFEST_LINES),
        ("fact_mywalmart_tasks", MYWALMART_TASKS),
        ("fact_shift_handoff_notes", SHIFT_HANDOFF_NOTES),
        ("dim_one_walmart_kb", ONE_WALMART_KB),
        ("fact_teams_messages", INITIAL_TEAMS_MESSAGES),
        ("fact_amp_communications", AMP_COMMUNICATIONS),
        ("fact_store_calendar_events", STORE_CALENDAR_EVENTS),
        ("fact_external_signals", EXTERNAL_SIGNALS),
        ("fact_customer_feedback", CUSTOMER_FEEDBACK),
        ("dim_manager_profiles", MANAGER_PROFILES),
    ):
        _seed_table(cur, table_name, shift_table_rows(table_name, records, target_date=resolved_date))
    conn.commit()
