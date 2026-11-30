"""Read-only department financial/operational performance and associate schedule tools."""

from __future__ import annotations

from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata


def _clean_opt(value: str | None, max_len: int = 120) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"Filter parameter exceeds maximum length of {max_len} characters.")
    return cleaned or None


def get_department_performance(
    division: str | None = None,
    department_id: str | None = None,
    include_hourly_pulse: bool = False,
) -> dict[str, Any]:
    """Retrieve raw unaggregated Store #2154 department financial and operational metrics.

    Returns raw POS sales vs. plan, COGS, budgeted vs. actual ops labor spend, CVP markdowns,
    OSCA in-stock checks, OPD pickup counts, service wait times, active/total bays or lanes,
    factual operational driver notes, and prior-day / week-to-date baseline telemetry
    (`prior_day_sales_usd`, `prior_day_transactions_count`, `prior_day_avg_wait_minutes`,
    `prior_day_osca_*`, `prior_day_opd_*`, `prior_day_markdown_cvp_usd`, `wtd_sales_plan_usd`,
    `wtd_sales_actual_usd`). Calling agents must compute margins, variances, fill rates,
    day-over-day changes ("what changed since yesterday"), week-to-date trends, and threshold
    statuses themselves.

    Args:
        division: Optional division filter (e.g. 'FRESH_GROCERY', 'GENERAL_MERCHANDISE', 'SPECIALTY_SERVICES').
        department_id: Optional department ID filter (e.g. 'DEPT-10', 'DEPT-92').
        include_hourly_pulse: When True, includes intra-day hourly sales, traffic, wait times, and open task curves.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_div = _clean_opt(division, 80)
    clean_dept = _clean_opt(department_id, 40)

    departments = store.query_department_performance(
        division=clean_div,
        department_id=clean_dept,
    )
    tables = ["fact_department_performance"]
    total_rows = len(departments)

    payload: dict[str, Any] = {
        "store_id": cfg.store_id,
        "filters": {
            "division": clean_div,
            "department_id": clean_dept,
            "include_hourly_pulse": bool(include_hourly_pulse),
        },
        "count": len(departments),
        "departments": departments,
    }

    if include_hourly_pulse:
        dept_ids = [str(d["department_id"]) for d in departments]
        hourly_pulse = store.query_hourly_pulse(dept_ids)
        tables.append("fact_hourly_store_pulse")
        total_rows += sum(len(points) for points in hourly_pulse.values())
        payload["hourly_pulse"] = hourly_pulse

    payload["bigquery_metadata"] = build_bq_metadata(tables, total_rows, cfg)
    return payload


def get_associate_schedules(
    department_id: str | None = None,
    attendance_status: str | None = None,
    certification: str | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Retrieve Store #2154 associate shift rosters, attendance statuses, WTD hours, and certifications.

    Useful for checking call-outs, overtime risk (WTD hours), active zone assignments, and finding
    cross-trained associates holding required certifications (e.g. 'TIA_CERTIFIED_TECH', 'PLE_FORKLIFT').

    Args:
        department_id: Optional home department ID filter (e.g. 'DEPT-10', 'DEPT-09').
        attendance_status: Optional attendance filter (e.g. 'CLOCKED_IN', 'CALLED_OUT', 'SCHEDULED_LATER', 'MEAL_BREAK').
        certification: Optional certification substring filter (e.g. 'TIA_CERTIFIED_TECH').
        query: Optional text search across associate ID, WIN, name, role, zone, or shift notes.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_dept = _clean_opt(department_id, 40)
    clean_att = _clean_opt(attendance_status, 40)
    clean_cert = _clean_opt(certification, 80)
    clean_query = _clean_opt(query, 200) or ""

    associates = store.query_associate_schedules(
        department_id=clean_dept,
        attendance_status=clean_att,
        certification=clean_cert,
        query=clean_query,
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "department_id": clean_dept,
            "attendance_status": clean_att,
            "certification": clean_cert,
            "query": clean_query,
        },
        "count": len(associates),
        "associates": associates,
        "bigquery_metadata": build_bq_metadata(
            ["fact_associate_schedules"], len(associates), cfg
        ),
    }
