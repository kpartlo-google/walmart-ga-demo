"""Parameterized Google BigQuery store adapter for Walmart Store #2154 operations."""

from __future__ import annotations

from datetime import date
import logging
import re
from typing import Any

from walmart_ops_mcp.data.bigquery_brief_queries import BigQueryBriefQueriesMixin
from walmart_ops_mcp.data.date_shift import (
    STATIC_DATE_TABLES,
    current_store_date,
    shift_value_dates,
)
from walmart_ops_mcp.data.warehouse_catalog import (
    ALLOWED_TABLES,
    KB_STOPWORDS,
    TABLE_COLUMNS,
    escape_like,
    extract_kb_keywords,
    rank_kb_articles,
    validate_table_name,
)

logger = logging.getLogger(__name__)

_SAFE_PROJECT_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_SAFE_DATASET_RE = re.compile(r"^[A-Za-z0-9_]{1,128}$")


class BigQueryOpsStore(BigQueryBriefQueriesMixin):
    """Parameterized BigQuery warehouse store activated when BACKEND=bigquery."""

    backend_name = "bigquery"

    def __init__(self, project_id: str, dataset: str) -> None:
        if not _SAFE_PROJECT_RE.match(project_id or ""):
            raise ValueError("Invalid GCP_PROJECT_ID for BigQuery backend.")
        if not _SAFE_DATASET_RE.match(dataset or ""):
            raise ValueError("Invalid BQ_DATASET for BigQuery backend.")
        self._project_id = project_id
        self._dataset = dataset
        self._client: Any = None
        self._bq_anchor_checked_on: date | None = None
        self._bq_date_delta_days: int = 0

    def _get_client(self) -> Any:
        if self._client is None:
            from google.cloud import bigquery  # type: ignore[import-not-found]

            self._client = bigquery.Client(project=self._project_id)
        return self._client

    def _table(self, name: str) -> str:
        safe = validate_table_name(name)
        return f"`{self._project_id}.{self._dataset}.{safe}`"

    def _get_bq_date_delta(self) -> int:
        """Compute days between BigQuery's stored shift_date anchor and today (cached per store day)."""
        today = current_store_date()
        if self._bq_anchor_checked_on == today:
            return self._bq_date_delta_days
        from google.cloud import bigquery  # type: ignore[import-not-found]

        try:
            sql = f"SELECT MAX(shift_date) AS anchor_date FROM {self._table('fact_department_performance')}"
            job = self._get_client().query(sql, job_config=bigquery.QueryJobConfig())
            rows = [dict(r.items()) for r in job.result()]
            raw = str(rows[0].get("anchor_date") or "").strip() if rows else ""
            delta = (today - date.fromisoformat(raw[:10])).days if len(raw) >= 10 else 0
        except Exception:
            delta = 0
        self._bq_anchor_checked_on = today
        self._bq_date_delta_days = delta
        return delta

    def _run_query(self, sql: str, params: list[Any]) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        try:
            job_config = bigquery.QueryJobConfig(query_parameters=params)
            job = self._get_client().query(sql, job_config=job_config)
            rows = [dict(row.items()) for row in job.result()]
            if rows and sql.lstrip().upper().startswith("SELECT"):
                is_static = any(f".{t}`" in sql for t in STATIC_DATE_TABLES)
                if not is_static:
                    delta = self._get_bq_date_delta()
                    if delta != 0:
                        rows = [shift_value_dates(r, delta) for r in rows]
            return rows
        except Exception:
            logger.exception("BigQuery parameterized query execution failed")
            raise RuntimeError("BigQuery warehouse query failed.") from None

    def query_department_performance(
        self, *, division: str | None = None, department_id: str | None = None
    ) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if division and division.strip():
            clauses.append("(UPPER(division) = @division OR UPPER(division) LIKE @div_like)")
            div = division.strip().upper()
            params.append(bigquery.ScalarQueryParameter("division", "STRING", div))
            params.append(bigquery.ScalarQueryParameter("div_like", "STRING", f"%{escape_like(div)}%"))
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        sql = f"SELECT * FROM {self._table('fact_department_performance')} WHERE {' AND '.join(clauses)} ORDER BY department_id ASC"
        return self._run_query(sql, params)

    def query_hourly_pulse(self, department_ids: list[str] | None = None) -> dict[str, list[dict[str, Any]]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        if department_ids is not None and not department_ids:
            return {}
        params: list[Any] = []
        where = "1 = 1"
        if department_ids is not None:
            where = "UPPER(department_id) IN UNNEST(@dept_ids)"
            params.append(bigquery.ArrayQueryParameter("dept_ids", "STRING", [d.upper() for d in department_ids]))
        sql = f"SELECT * FROM {self._table('fact_hourly_store_pulse')} WHERE {where} ORDER BY department_id ASC, hour_order ASC"
        rows = self._run_query(sql, params)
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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if department_id and department_id.strip():
            clauses.append("UPPER(home_department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if attendance_status and attendance_status.strip():
            clauses.append("UPPER(attendance_status) = @att")
            params.append(bigquery.ScalarQueryParameter("att", "STRING", attendance_status.strip().upper()))
        if certification and certification.strip():
            clauses.append("UPPER(IFNULL(certifications, '')) LIKE @cert")
            params.append(bigquery.ScalarQueryParameter("cert", "STRING", f"%{escape_like(certification.strip().upper())}%"))
        if query and query.strip():
            clauses.append(
                "(UPPER(associate_id) LIKE @q OR UPPER(win_number) LIKE @q OR UPPER(full_name) LIKE @q "
                "OR UPPER(role_title) LIKE @q OR UPPER(IFNULL(current_assigned_zone, '')) LIKE @q "
                "OR UPPER(IFNULL(shift_note, '')) LIKE @q)"
            )
            params.append(bigquery.ScalarQueryParameter("q", "STRING", f"%{escape_like(query.strip().upper())}%"))
        sql = f"SELECT * FROM {self._table('fact_associate_schedules')} WHERE {' AND '.join(clauses)} ORDER BY home_department_id ASC, associate_id ASC"
        return self._run_query(sql, params)

    def query_skus(
        self, *, query: str = "", department_id: str | None = None, sku_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if sku_ids is not None:
            if not sku_ids:
                return []
            clauses.append("UPPER(sku_id) IN UNNEST(@sku_ids)")
            params.append(bigquery.ArrayQueryParameter("sku_ids", "STRING", [s.strip().upper() for s in sku_ids]))
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if query and query.strip():
            for idx, tok in enumerate(query.strip().split()[:8]):
                pname = f"tok_{idx}"
                clauses.append(
                    f"(UPPER(sku_id) LIKE @{pname} OR UPPER(wm_item_number) LIKE @{pname} OR UPPER(upc) LIKE @{pname} "
                    f"OR UPPER(product_name) LIKE @{pname} OR UPPER(brand) LIKE @{pname} "
                    f"OR UPPER(subcategory) LIKE @{pname} OR UPPER(IFNULL(spec_detail, '')) LIKE @{pname})"
                )
                params.append(bigquery.ScalarQueryParameter(pname, "STRING", f"%{escape_like(tok.upper())}%"))
        sql = f"SELECT * FROM {self._table('dim_skus')} WHERE {' AND '.join(clauses)} ORDER BY department_id ASC, sku_id ASC"
        return self._run_query(sql, params)

    def query_sku_relationships(self, source_sku_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        if not source_sku_ids:
            return {}
        sql = (
            "SELECT g.source_sku_id, g.relation_type, g.target_sku_id, g.rationale, "
            "s.product_name AS target_product_name, s.brand AS target_brand, "
            "s.retail_price_usd AS target_retail_price_usd, s.on_hand_qty AS target_on_hand_qty "
            f"FROM {self._table('sku_relationship_graph')} g "
            f"LEFT JOIN {self._table('dim_skus')} s ON g.target_sku_id = s.sku_id "
            "WHERE g.source_sku_id IN UNNEST(@src_ids) ORDER BY g.source_sku_id ASC, g.target_sku_id ASC"
        )
        rows = self._run_query(sql, [bigquery.ArrayQueryParameter("src_ids", "STRING", source_sku_ids)])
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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if sku_id and sku_id.strip():
            clauses.append(
                f"trailer_id IN (SELECT trailer_id FROM {self._table('fact_truck_manifest_lines')} WHERE UPPER(sku_id) = @sku_id)"
            )
            params.append(bigquery.ScalarQueryParameter("sku_id", "STRING", sku_id.strip().upper()))
        if trailer_id and trailer_id.strip():
            clauses.append("UPPER(trailer_id) = @trailer_id")
            params.append(bigquery.ScalarQueryParameter("trailer_id", "STRING", trailer_id.strip().upper()))
        if freight_type and freight_type.strip():
            clauses.append("UPPER(freight_type) = @freight_type")
            params.append(bigquery.ScalarQueryParameter("freight_type", "STRING", freight_type.strip().upper()))
        if unload_status and unload_status.strip():
            clauses.append("UPPER(unload_status) = @unload_status")
            params.append(bigquery.ScalarQueryParameter("unload_status", "STRING", unload_status.strip().upper()))
        trucks = self._run_query(
            f"SELECT * FROM {self._table('fact_inbound_trucks')} WHERE {' AND '.join(clauses)} ORDER BY scheduled_arrival ASC, trailer_id ASC",
            params,
        )
        if not trucks:
            return []
        t_ids = [t["trailer_id"] for t in trucks]
        lines = self._run_query(
            f"SELECT * FROM {self._table('fact_truck_manifest_lines')} WHERE trailer_id IN UNNEST(@t_ids) ORDER BY trailer_id ASC, line_number ASC",
            [bigquery.ArrayQueryParameter("t_ids", "STRING", t_ids)],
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
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        bucket = (status_bucket or "ALL").strip().upper()
        if bucket == "OPEN_BACKLOG":
            clauses.append("UPPER(status) IN ('OPEN', 'IN_PROGRESS', 'OVERDUE')")
        elif bucket == "HISTORICAL":
            clauses.append("UPPER(status) IN ('COMPLETED', 'DEFERRED_HANDOFF')")
        elif bucket != "ALL":
            clauses.append("UPPER(status) = @status_val")
            params.append(bigquery.ScalarQueryParameter("status_val", "STRING", bucket))
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if assigned_associate_id and assigned_associate_id.strip():
            clauses.append("UPPER(IFNULL(assigned_associate_id, '')) = @assoc_id")
            params.append(bigquery.ScalarQueryParameter("assoc_id", "STRING", assigned_associate_id.strip().upper()))
        if shift_window and shift_window.strip():
            clauses.append("UPPER(IFNULL(shift_window, '')) = @shift_win")
            params.append(bigquery.ScalarQueryParameter("shift_win", "STRING", shift_window.strip().upper()))
        if priority and priority.strip():
            clauses.append("UPPER(priority) = @prio")
            params.append(bigquery.ScalarQueryParameter("prio", "STRING", priority.strip().upper()))
        sql = f"SELECT * FROM {self._table('fact_mywalmart_tasks')} WHERE {' AND '.join(clauses)} ORDER BY task_id ASC"
        return self._run_query(sql, params)

    def query_shift_handoff_notes(
        self,
        *,
        shift_date: str | None = None,
        from_shift: str | None = None,
        to_shift: str | None = None,
        department_id: str | None = None,
        unresolved_only: bool = False,
    ) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if shift_date and shift_date.strip():
            clauses.append("shift_date = @sdate")
            params.append(bigquery.ScalarQueryParameter("sdate", "STRING", shift_date.strip()))
        if from_shift and from_shift.strip():
            clauses.append("UPPER(from_shift) = @fshift")
            params.append(bigquery.ScalarQueryParameter("fshift", "STRING", from_shift.strip().upper()))
        if to_shift and to_shift.strip():
            clauses.append("UPPER(to_shift) = @tshift")
            params.append(bigquery.ScalarQueryParameter("tshift", "STRING", to_shift.strip().upper()))
        if department_id and department_id.strip():
            clauses.append("UPPER(department_id) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        if unresolved_only:
            clauses.append("TRIM(IFNULL(unresolved_task_ids, '')) != ''")
        sql = f"SELECT * FROM {self._table('fact_shift_handoff_notes')} WHERE {' AND '.join(clauses)} ORDER BY created_at DESC, handoff_id DESC"
        return self._run_query(sql, params)

    def search_one_walmart_kb(
        self,
        *,
        query: str = "",
        doc_type: str | None = None,
        department_id: str | None = None,
        doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        clauses, params = ["1 = 1"], []
        if doc_id and doc_id.strip():
            clauses.append("UPPER(doc_id) = @doc_id")
            params.append(bigquery.ScalarQueryParameter("doc_id", "STRING", doc_id.strip().upper()))
        if doc_type and doc_type.strip():
            clauses.append("UPPER(doc_type) = @doc_type")
            params.append(bigquery.ScalarQueryParameter("doc_type", "STRING", doc_type.strip().upper()))
        if department_id and department_id.strip():
            clauses.append("UPPER(IFNULL(department_id, '')) = @dept_id")
            params.append(bigquery.ScalarQueryParameter("dept_id", "STRING", department_id.strip().upper()))
        keywords = extract_kb_keywords(query) if query and query.strip() else []
        if keywords:
            or_parts = []
            for idx, kw in enumerate(keywords):
                pname = f"kw_{idx}"
                or_parts.append(
                    f"(UPPER(doc_id) LIKE @{pname} OR UPPER(title) LIKE @{pname} OR UPPER(category) LIKE @{pname} "
                    f"OR UPPER(IFNULL(department_id, '')) LIKE @{pname} OR UPPER(summary) LIKE @{pname} "
                    f"OR UPPER(policy_rules_text) LIKE @{pname})"
                )
                params.append(bigquery.ScalarQueryParameter(pname, "STRING", f"%{escape_like(kw.upper())}%"))
            clauses.append("(" + " OR ".join(or_parts) + ")")
        rows = self._run_query(
            f"SELECT * FROM {self._table('dim_one_walmart_kb')} WHERE {' AND '.join(clauses)} ORDER BY doc_id ASC",
            params,
        )
        return rank_kb_articles(rows, keywords) if keywords else rows

    def insert_teams_message(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        cols = TABLE_COLUMNS["fact_teams_messages"]
        placeholders = ", ".join(f"@{c}" for c in cols)
        params = [bigquery.ScalarQueryParameter(c, "STRING", record.get(c)) for c in cols]
        self._run_query(f"INSERT INTO {self._table('fact_teams_messages')} ({', '.join(cols)}) VALUES ({placeholders})", params)
        return self._run_query(
            f"SELECT * FROM {self._table('fact_teams_messages')} WHERE recipient_or_channel = @chan ORDER BY sent_at DESC, message_id DESC LIMIT 5",
            [bigquery.ScalarQueryParameter("chan", "STRING", record["recipient_or_channel"])],
        )

    def insert_shift_handoff_note(self, record: dict[str, Any]) -> dict[str, Any]:
        from google.cloud import bigquery  # type: ignore[import-not-found]

        cols = TABLE_COLUMNS["fact_shift_handoff_notes"]
        placeholders = ", ".join(f"@{c}" for c in cols)
        params = [bigquery.ScalarQueryParameter(c, "STRING", record.get(c)) for c in cols]
        self._run_query(f"INSERT INTO {self._table('fact_shift_handoff_notes')} ({', '.join(cols)}) VALUES ({placeholders})", params)
        return dict(record)


__all__ = [
    "ALLOWED_TABLES",
    "BigQueryOpsStore",
    "KB_STOPWORDS",
    "TABLE_COLUMNS",
    "escape_like",
    "extract_kb_keywords",
    "rank_kb_articles",
    "validate_table_name",
]
