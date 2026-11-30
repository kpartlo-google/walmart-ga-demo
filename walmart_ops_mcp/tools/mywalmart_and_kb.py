"""Read-only MyWalmart task queues, shift handoff logs, and One Walmart KB search tools."""

from __future__ import annotations

from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata

_VALID_STATUS_BUCKETS: frozenset[str] = frozenset(
    {
        "ALL",
        "OPEN_BACKLOG",
        "HISTORICAL",
        "OPEN",
        "IN_PROGRESS",
        "OVERDUE",
        "COMPLETED",
        "DEFERRED_HANDOFF",
    }
)


def _clean_opt(value: str | None, max_len: int = 120) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"Filter parameter exceeds maximum length of {max_len} characters.")
    return cleaned or None


def get_mywalmart_tasks(
    status_bucket: str = "ALL",
    department_id: str | None = None,
    assigned_associate_id: str | None = None,
    shift_window: str | None = None,
    priority: str | None = None,
) -> dict[str, Any]:
    """Retrieve Store #2154 MyWalmart operational tasks across open backlog and historical runs.

    Args:
        status_bucket: 'OPEN_BACKLOG' (OPEN, IN_PROGRESS, OVERDUE), 'HISTORICAL' (COMPLETED, DEFERRED_HANDOFF), or 'ALL'.
        department_id: Optional department filter (e.g. 'DEPT-10', 'DEPT-92').
        assigned_associate_id: Optional associate ID filter (e.g. 'ASSOC-2154-04').
        shift_window: Optional shift window filter (e.g. 'OPENING', 'MIDDAY', 'CLOSING', 'OVERNIGHT').
        priority: Optional priority filter (e.g. 'CRITICAL', 'HIGH', 'MEDIUM', 'NORMAL').
    """
    cfg = get_settings()
    store = get_store(cfg)
    bucket_norm = (status_bucket or "ALL").strip().upper()
    if bucket_norm not in _VALID_STATUS_BUCKETS:
        raise ValueError(
            "status_bucket must be 'OPEN_BACKLOG', 'HISTORICAL', or 'ALL' (or an exact task status)."
        )

    clean_dept = _clean_opt(department_id, 40)
    clean_assoc = _clean_opt(assigned_associate_id, 60)
    clean_shift = _clean_opt(shift_window, 40)
    clean_prio = _clean_opt(priority, 40)

    tasks = store.query_mywalmart_tasks(
        status_bucket=bucket_norm,
        department_id=clean_dept,
        assigned_associate_id=clean_assoc,
        shift_window=clean_shift,
        priority=clean_prio,
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "status_bucket": bucket_norm,
            "department_id": clean_dept,
            "assigned_associate_id": clean_assoc,
            "shift_window": clean_shift,
            "priority": clean_prio,
        },
        "count": len(tasks),
        "tasks": tasks,
        "bigquery_metadata": build_bq_metadata(["fact_mywalmart_tasks"], len(tasks), cfg),
    }


def get_shift_handoff_notes(
    shift_date: str | None = None,
    from_shift: str | None = None,
    to_shift: str | None = None,
    department_id: str | None = None,
    unresolved_only: bool = False,
) -> dict[str, Any]:
    """Retrieve Store #2154 Coach/Team Lead shift-to-shift handoff notes and unresolved task links.

    Args:
        shift_date: Optional YYYY-MM-DD shift date filter.
        from_shift: Optional outgoing shift filter (e.g. 'OVERNIGHT', 'OPENING', 'MIDDAY', 'CLOSING').
        to_shift: Optional incoming shift filter (e.g. 'OPENING', 'MIDDAY', 'CLOSING', 'OVERNIGHT').
        department_id: Optional department filter (e.g. 'DEPT-10', 'STOREWIDE').
        unresolved_only: When True, filters to handoffs carrying non-empty unresolved_task_ids.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_date = _clean_opt(shift_date, 20)
    clean_from = _clean_opt(from_shift, 40)
    clean_to = _clean_opt(to_shift, 40)
    clean_dept = _clean_opt(department_id, 40)

    notes = store.query_shift_handoff_notes(
        shift_date=clean_date,
        from_shift=clean_from,
        to_shift=clean_to,
        department_id=clean_dept,
        unresolved_only=bool(unresolved_only),
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "shift_date": clean_date,
            "from_shift": clean_from,
            "to_shift": clean_to,
            "department_id": clean_dept,
            "unresolved_only": bool(unresolved_only),
        },
        "count": len(notes),
        "handoff_notes": notes,
        "bigquery_metadata": build_bq_metadata(
            ["fact_shift_handoff_notes"], len(notes), cfg
        ),
    }


def search_one_walmart_kb(
    query: str = "",
    doc_type: str | None = None,
    department_id: str | None = None,
    doc_id: str | None = None,
) -> dict[str, Any]:
    """Search One Walmart standard operating procedures (SOPs), safety rules, and compliance policies.

    Supports multi-word keyword queries (e.g. 'tire torque bay safety', 'battery core', 'cold chain',
    'ACC') across document IDs, titles, categories, summaries, and policy rule text.

    Args:
        query: Keyword or phrase query for One Walmart SOPs and policies.
        doc_type: Optional document type filter (e.g. 'SOP', 'SAFETY_POLICY', 'COMPLIANCE_GUIDE', 'HR_POLICY').
        department_id: Optional department filter (e.g. 'DEPT-10', 'STOREWIDE').
        doc_id: Optional exact One Walmart document ID (e.g. 'OW-SOP-ACC-104').
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_query = _clean_opt(query, 240) or ""
    clean_type = _clean_opt(doc_type, 60)
    clean_dept = _clean_opt(department_id, 40)
    clean_doc_id = _clean_opt(doc_id, 60)

    articles = store.search_one_walmart_kb(
        query=clean_query,
        doc_type=clean_type,
        department_id=clean_dept,
        doc_id=clean_doc_id,
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "query": clean_query,
            "doc_type": clean_type,
            "department_id": clean_dept,
            "doc_id": clean_doc_id,
        },
        "count": len(articles),
        "articles": articles,
        "bigquery_metadata": build_bq_metadata(
            ["dim_one_walmart_kb"], len(articles), cfg
        ),
    }
