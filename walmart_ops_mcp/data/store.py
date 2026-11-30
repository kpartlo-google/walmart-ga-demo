"""Thread-safe local SQLite BigQuery mirror and store factory for Store #2154."""

from __future__ import annotations

import logging
import sqlite3
import threading
from typing import Any, Sequence

from walmart_ops_mcp.config import Settings, get_settings
from walmart_ops_mcp.data.bigquery_store import BigQueryOpsStore
from walmart_ops_mcp.data.date_shift import current_store_date
from walmart_ops_mcp.data.sqlite_brief_queries import SQLiteBriefQueriesMixin
from walmart_ops_mcp.data.sqlite_schema import (
    StoreOpsStore,
    initialize_and_seed_sqlite,
    resolve_sqlite_target,
)
from walmart_ops_mcp.data.warehouse_catalog import (
    ALLOWED_TABLES,
    TABLE_COLUMNS,
    escape_like,
    extract_kb_keywords,
    rank_kb_articles,
)

logger = logging.getLogger(__name__)


class SQLiteOpsStore(SQLiteBriefQueriesMixin):
    """Deterministic in-memory/file SQLite mirror of the 16 Store #2154 BigQuery tables."""

    backend_name = "sqlite_local"

    def __init__(self, sqlite_path: str = ":memory:") -> None:
        target = resolve_sqlite_target(sqlite_path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(target, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._seeded_date = current_store_date()
        with self._lock:
            initialize_and_seed_sqlite(self._conn, target_date=self._seeded_date)

    def _ensure_current_date(self) -> None:
        today = current_store_date()
        if today != self._seeded_date:
            self._seeded_date = today
            initialize_and_seed_sqlite(self._conn, target_date=today)

    def _query_rows(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        try:
            with self._lock:
                self._ensure_current_date()
                rows = self._conn.execute(sql, tuple(params)).fetchall()
                return [dict(r) for r in rows]
        except sqlite3.Error:
            logger.exception("SQLite mirror query execution failed")
            raise RuntimeError("Operational database query failed.") from None

    def _exec_write(self, sql: str, params: Sequence[Any]) -> None:
        try:
            with self._lock:
                self._ensure_current_date()
                self._conn.execute(sql, tuple(params))
                self._conn.commit()
        except sqlite3.Error:
            logger.exception("SQLite mirror write execution failed")
            raise RuntimeError("Operational database write failed.") from None

    def query_department_performance(
        self, *, division: str | None = None, department_id: str | None = None
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if division and division.strip():
            div = division.strip().upper()
            clauses.append("(UPPER(division) = ? OR UPPER(division) LIKE ? ESCAPE '\\')")
            params.extend([div, f"%{escape_like(div)}%"])
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = ?")
            params.append(department_id.strip().upper())
        return self._query_rows(
            f"SELECT * FROM fact_department_performance WHERE {' AND '.join(clauses)} ORDER BY department_id ASC",
            params,
        )

    def query_hourly_pulse(
        self, department_ids: list[str] | None = None
    ) -> dict[str, list[dict[str, Any]]]:
        if department_ids is not None and not department_ids:
            return {}
        params: list[Any] = []
        where = "1 = 1"
        if department_ids is not None:
            placeholders = ", ".join("?" for _ in department_ids)
            where = f"UPPER(department_id) IN ({placeholders})"
            params.extend(d.upper() for d in department_ids)
        rows = self._query_rows(
            f"SELECT * FROM fact_hourly_store_pulse WHERE {where} ORDER BY department_id ASC, hour_order ASC",
            params,
        )
        grouped: dict[str, list[dict[str, Any]]] = {d: [] for d in (department_ids or [])}
        for r in rows:
            grouped.setdefault(r["department_id"], []).append(r)
        return grouped

    def query_associate_schedules(
        self,
        *,
        department_id: str | None = None,
        attendance_status: str | None = None,
        certification: str | None = None,
        query: str = "",
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if department_id and department_id.strip():
            clauses.append("UPPER(home_department_id) = ?")
            params.append(department_id.strip().upper())
        if attendance_status and attendance_status.strip():
            clauses.append("UPPER(attendance_status) = ?")
            params.append(attendance_status.strip().upper())
        if certification and certification.strip():
            clauses.append("UPPER(COALESCE(certifications, '')) LIKE ? ESCAPE '\\'")
            params.append(f"%{escape_like(certification.strip().upper())}%")
        if query and query.strip():
            pat = f"%{escape_like(query.strip().upper())}%"
            clauses.append(
                "(UPPER(associate_id) LIKE ? ESCAPE '\\' OR UPPER(win_number) LIKE ? ESCAPE '\\' "
                "OR UPPER(full_name) LIKE ? ESCAPE '\\' OR UPPER(role_title) LIKE ? ESCAPE '\\' "
                "OR UPPER(COALESCE(current_assigned_zone, '')) LIKE ? ESCAPE '\\' "
                "OR UPPER(COALESCE(shift_note, '')) LIKE ? ESCAPE '\\')"
            )
            params.extend([pat] * 6)
        return self._query_rows(
            f"SELECT * FROM fact_associate_schedules WHERE {' AND '.join(clauses)} ORDER BY home_department_id ASC, associate_id ASC",
            params,
        )

    def query_skus(
        self, *, query: str = "", department_id: str | None = None, sku_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if sku_ids is not None:
            if not sku_ids:
                return []
            placeholders = ", ".join("?" for _ in sku_ids)
            clauses.append(f"UPPER(sku_id) IN ({placeholders})")
            params.extend(s.strip().upper() for s in sku_ids)
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = ?")
            params.append(department_id.strip().upper())
        if query and query.strip():
            for tok in query.strip().split()[:8]:
                pat = f"%{escape_like(tok.upper())}%"
                clauses.append(
                    "(UPPER(sku_id) LIKE ? ESCAPE '\\' OR UPPER(wm_item_number) LIKE ? ESCAPE '\\' "
                    "OR UPPER(upc) LIKE ? ESCAPE '\\' OR UPPER(product_name) LIKE ? ESCAPE '\\' "
                    "OR UPPER(brand) LIKE ? ESCAPE '\\' OR UPPER(subcategory) LIKE ? ESCAPE '\\' "
                    "OR UPPER(COALESCE(spec_detail, '')) LIKE ? ESCAPE '\\')"
                )
                params.extend([pat] * 7)
        return self._query_rows(
            f"SELECT * FROM dim_skus WHERE {' AND '.join(clauses)} ORDER BY department_id ASC, sku_id ASC",
            params,
        )

    def query_sku_relationships(self, source_sku_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        if not source_sku_ids:
            return {}
        placeholders = ", ".join("?" for _ in source_sku_ids)
        rows = self._query_rows(
            "SELECT g.source_sku_id, g.relation_type, g.target_sku_id, g.rationale, "
            "s.product_name AS target_product_name, s.brand AS target_brand, "
            "s.retail_price_usd AS target_retail_price_usd, s.on_hand_qty AS target_on_hand_qty "
            "FROM sku_relationship_graph g LEFT JOIN dim_skus s ON g.target_sku_id = s.sku_id "
            f"WHERE g.source_sku_id IN ({placeholders}) ORDER BY g.source_sku_id ASC, g.target_sku_id ASC",
            source_sku_ids,
        )
        grouped: dict[str, list[dict[str, Any]]] = {sid: [] for sid in source_sku_ids}
        for r in rows:
            grouped.setdefault(r["source_sku_id"], []).append(r)
        return grouped

    def query_inbound_truck_manifests(
        self,
        *,
        trailer_id: str | None = None,
        freight_type: str | None = None,
        unload_status: str | None = None,
        sku_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if sku_id and sku_id.strip():
            clauses.append(
                "trailer_id IN (SELECT trailer_id FROM fact_truck_manifest_lines WHERE UPPER(sku_id) = ?)"
            )
            params.append(sku_id.strip().upper())
        if trailer_id and trailer_id.strip():
            clauses.append("UPPER(trailer_id) = ?")
            params.append(trailer_id.strip().upper())
        if freight_type and freight_type.strip():
            clauses.append("UPPER(freight_type) = ?")
            params.append(freight_type.strip().upper())
        if unload_status and unload_status.strip():
            clauses.append("UPPER(unload_status) = ?")
            params.append(unload_status.strip().upper())
        trucks = self._query_rows(
            f"SELECT * FROM fact_inbound_trucks WHERE {' AND '.join(clauses)} ORDER BY scheduled_arrival ASC, trailer_id ASC",
            params,
        )
        if not trucks:
            return []
        t_ids = [t["trailer_id"] for t in trucks]
        placeholders = ", ".join("?" for _ in t_ids)
        lines = self._query_rows(
            f"SELECT * FROM fact_truck_manifest_lines WHERE trailer_id IN ({placeholders}) ORDER BY trailer_id ASC, line_number ASC",
            t_ids,
        )
        by_trailer: dict[str, list[dict[str, Any]]] = {tid: [] for tid in t_ids}
        for ln in lines:
            by_trailer.setdefault(ln["trailer_id"], []).append(ln)
        return [{**t, "manifest_lines": by_trailer.get(t["trailer_id"], [])} for t in trucks]

    def query_mywalmart_tasks(
        self,
        *,
        status_bucket: str = "ALL",
        department_id: str | None = None,
        assigned_associate_id: str | None = None,
        shift_window: str | None = None,
        priority: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        bucket = (status_bucket or "ALL").strip().upper()
        if bucket == "OPEN_BACKLOG":
            clauses.append("UPPER(status) IN ('OPEN', 'IN_PROGRESS', 'OVERDUE')")
        elif bucket == "HISTORICAL":
            clauses.append("UPPER(status) IN ('COMPLETED', 'DEFERRED_HANDOFF')")
        elif bucket != "ALL":
            clauses.append("UPPER(status) = ?")
            params.append(bucket)
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = ?")
            params.append(department_id.strip().upper())
        if assigned_associate_id and assigned_associate_id.strip():
            clauses.append("UPPER(COALESCE(assigned_associate_id, '')) = ?")
            params.append(assigned_associate_id.strip().upper())
        if shift_window and shift_window.strip():
            clauses.append("UPPER(COALESCE(shift_window, '')) = ?")
            params.append(shift_window.strip().upper())
        if priority and priority.strip():
            clauses.append("UPPER(priority) = ?")
            params.append(priority.strip().upper())
        return self._query_rows(
            f"SELECT * FROM fact_mywalmart_tasks WHERE {' AND '.join(clauses)} ORDER BY task_id ASC",
            params,
        )

    def query_shift_handoff_notes(
        self,
        *,
        shift_date: str | None = None,
        from_shift: str | None = None,
        to_shift: str | None = None,
        department_id: str | None = None,
        unresolved_only: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if shift_date and shift_date.strip():
            clauses.append("shift_date = ?")
            params.append(shift_date.strip())
        if from_shift and from_shift.strip():
            clauses.append("UPPER(from_shift) = ?")
            params.append(from_shift.strip().upper())
        if to_shift and to_shift.strip():
            clauses.append("UPPER(to_shift) = ?")
            params.append(to_shift.strip().upper())
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = ?")
            params.append(department_id.strip().upper())
        if unresolved_only:
            clauses.append("TRIM(COALESCE(unresolved_task_ids, '')) != ''")
        return self._query_rows(
            f"SELECT * FROM fact_shift_handoff_notes WHERE {' AND '.join(clauses)} ORDER BY created_at DESC, handoff_id DESC",
            params,
        )

    def search_one_walmart_kb(
        self,
        *,
        query: str = "",
        doc_type: str | None = None,
        department_id: str | None = None,
        doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []
        if doc_id and doc_id.strip():
            clauses.append("UPPER(doc_id) = ?")
            params.append(doc_id.strip().upper())
        if doc_type and doc_type.strip():
            clauses.append("UPPER(doc_type) = ?")
            params.append(doc_type.strip().upper())
        if department_id and department_id.strip():
            clauses.append("UPPER(COALESCE(department_id, '')) = ?")
            params.append(department_id.strip().upper())
        keywords = extract_kb_keywords(query) if query and query.strip() else []
        if keywords:
            or_parts = []
            for kw in keywords:
                pat = f"%{escape_like(kw.upper())}%"
                or_parts.append(
                    "(UPPER(doc_id) LIKE ? ESCAPE '\\' OR UPPER(title) LIKE ? ESCAPE '\\' "
                    "OR UPPER(category) LIKE ? ESCAPE '\\' OR UPPER(COALESCE(department_id, '')) LIKE ? ESCAPE '\\' "
                    "OR UPPER(summary) LIKE ? ESCAPE '\\' OR UPPER(policy_rules_text) LIKE ? ESCAPE '\\')"
                )
                params.extend([pat] * 6)
            clauses.append("(" + " OR ".join(or_parts) + ")")
        rows = self._query_rows(
            f"SELECT * FROM dim_one_walmart_kb WHERE {' AND '.join(clauses)} ORDER BY doc_id ASC",
            params,
        )
        return rank_kb_articles(rows, keywords) if keywords else rows

    def insert_teams_message(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        cols = TABLE_COLUMNS["fact_teams_messages"]
        placeholders = ", ".join("?" for _ in cols)
        self._exec_write(
            f"INSERT INTO fact_teams_messages ({', '.join(cols)}) VALUES ({placeholders})",
            [record.get(c) for c in cols],
        )
        return self._query_rows(
            "SELECT * FROM fact_teams_messages WHERE recipient_or_channel = ? ORDER BY sent_at DESC, message_id DESC LIMIT 5",
            [record["recipient_or_channel"]],
        )

    def insert_shift_handoff_note(self, record: dict[str, Any]) -> dict[str, Any]:
        cols = TABLE_COLUMNS["fact_shift_handoff_notes"]
        placeholders = ", ".join("?" for _ in cols)
        self._exec_write(
            f"INSERT INTO fact_shift_handoff_notes ({', '.join(cols)}) VALUES ({placeholders})",
            [record.get(c) for c in cols],
        )
        return dict(record)


_STORE_CACHE: dict[tuple[str, str, str, str], StoreOpsStore] = {}
_CACHE_LOCK = threading.Lock()


def get_store(settings: Settings | None = None) -> StoreOpsStore:
    """Return a cached StoreOpsStore instance for the current settings."""
    cfg = settings or get_settings()
    key = (cfg.backend, cfg.sqlite_path, cfg.gcp_project_id, cfg.bq_dataset)
    with _CACHE_LOCK:
        if key not in _STORE_CACHE:
            if cfg.backend == "bigquery":
                _STORE_CACHE[key] = BigQueryOpsStore(cfg.gcp_project_id, cfg.bq_dataset)
            else:
                _STORE_CACHE[key] = SQLiteOpsStore(cfg.sqlite_path)
        return _STORE_CACHE[key]


__all__ = [
    "ALLOWED_TABLES",
    "BigQueryOpsStore",
    "SQLiteOpsStore",
    "StoreOpsStore",
    "TABLE_COLUMNS",
    "get_store",
]
