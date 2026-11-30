"""Read-only Field Manager Daily Brief context tools (profiles, AMP/Teams, calendar/signals, feedback)."""

from __future__ import annotations

import json
import re
from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean_opt(value: str | None, max_len: int = 120) -> str | None:
    """Trim and validate an optional filter parameter against length and control characters."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Filter parameter must be a string.")
    if _CONTROL_CHAR_RE.search(value) or "\r" in value or "\n" in value:
        raise ValueError("Filter parameter contains disallowed control or newline characters.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"Filter parameter exceeds maximum length of {max_len} characters.")
    return cleaned or None


def _parse_learned_preferences(raw_json: Any) -> list[dict[str, Any]]:
    """Safely parse `learned_preferences_json` into a list of preference objects."""
    if isinstance(raw_json, list):
        return [item for item in raw_json if isinstance(item, dict)]
    if not isinstance(raw_json, str) or not raw_json.strip():
        return []
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict)]


def get_manager_daily_brief_context(
    manager_id: str | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Retrieve Store #2154 manager daily brief profiles, snapshot metadata, and learned preferences.

    Preserves raw profile fields (`brief_snapshot_id`, `brief_generated_at`,
    `brief_data_cutoff_at`, `personalization_maturity`, `preferred_layout_style`,
    `preferred_detail_level`, `priority_focus_topics`) and parses `learned_preferences_json`
    into a structured `learned_preferences` list.

    Args:
        manager_id: Optional manager ID filter (e.g. 'MGR-2154-01').
        query: Optional text search across manager name, role, divisions, or preference topics.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_mgr = _clean_opt(manager_id, 60)
    clean_query = _clean_opt(query, 200) or ""

    raw_profiles = store.query_manager_profiles(
        manager_id=clean_mgr,
        query=clean_query,
    )
    profiles = [
        {
            **profile,
            "learned_preferences": _parse_learned_preferences(
                profile.get("learned_preferences_json")
            ),
        }
        for profile in raw_profiles
    ]

    return {
        "store_id": cfg.store_id,
        "filters": {
            "manager_id": clean_mgr,
            "query": clean_query,
        },
        "count": len(profiles),
        "manager_profiles": profiles,
        "bigquery_metadata": build_bq_metadata(
            ["dim_manager_profiles"], len(profiles), cfg
        ),
    }


def get_communications_and_amp(
    department_id: str | None = None,
    visibility_tier: str | None = None,
    category: str | None = None,
    status: str | None = None,
    query: str = "",
    include_teams_messages: bool = True,
    teams_channel: str | None = None,
) -> dict[str, Any]:
    """Retrieve Store #2154 AMP corporate/home-office communications and recent Teams messages.

    Args:
        department_id: Optional department filter (e.g. 'DEPT-10', 'STOREWIDE').
        visibility_tier: Optional AMP visibility tier filter (e.g. 'MANDATORY_CORPORATE', 'ROLE_RELEVANT').
        category: Optional AMP communication category filter.
        status: Optional AMP action status filter (e.g. 'ACTION_REQUIRED', 'ACKNOWLEDGED_IN_PROGRESS', 'ACTIVE').
        query: Optional keyword search across AMP titles, summaries, and required actions.
        include_teams_messages: When True, includes recent Microsoft Teams messages (limit 25).
        teams_channel: Optional Teams channel or recipient filter (e.g. '#store-2154-acc-ops').
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_dept = _clean_opt(department_id, 40)
    clean_vis = _clean_opt(visibility_tier, 60)
    clean_cat = _clean_opt(category, 60)
    clean_status = _clean_opt(status, 60)
    clean_query = _clean_opt(query, 200) or ""
    clean_channel = _clean_opt(teams_channel, 120)

    amp_items = store.query_amp_communications(
        department_id=clean_dept,
        visibility_tier=clean_vis,
        category=clean_cat,
        status=clean_status,
        query=clean_query,
    )

    tables = ["fact_amp_communications"]
    teams_msgs: list[dict[str, Any]] = []
    if include_teams_messages:
        teams_msgs = store.query_teams_messages(
            channel_or_recipient=clean_channel,
            department_id=clean_dept,
            limit=25,
        )
        tables.append("fact_teams_messages")

    total_rows = len(amp_items) + len(teams_msgs)
    return {
        "store_id": cfg.store_id,
        "filters": {
            "department_id": clean_dept,
            "visibility_tier": clean_vis,
            "category": clean_cat,
            "status": clean_status,
            "query": clean_query,
            "include_teams_messages": bool(include_teams_messages),
            "teams_channel": clean_channel,
        },
        "amp_count": len(amp_items),
        "amp_communications": amp_items,
        "teams_count": len(teams_msgs),
        "teams_messages": teams_msgs,
        "bigquery_metadata": build_bq_metadata(tables, total_rows, cfg),
    }


def get_calendar_and_external_signals(
    event_date: str | None = None,
    event_type: str | None = None,
    signal_type: str | None = None,
    severity: str | None = None,
    department_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve Store #2154 store calendar events (walks, visits, huddles) and external operational signals.

    Args:
        event_date: Optional YYYY-MM-DD event date filter.
        event_type: Optional calendar event type filter (e.g. 'MARKET_WALK', 'DAILY_HUDDLE', 'COMPLIANCE_WINDOW').
        signal_type: Optional external signal type filter (e.g. 'WEATHER_ADVISORY', 'LOCAL_TRAFFIC', 'COMPETITOR_SIGNAL', 'LOCAL_EVENT').
        severity: Optional external signal severity filter (e.g. 'CRITICAL', 'HIGH', 'MEDIUM', 'NORMAL').
        department_id: Optional department filter applied to calendar events and external signals.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_date = _clean_opt(event_date, 20)
    clean_etype = _clean_opt(event_type, 60)
    clean_stype = _clean_opt(signal_type, 60)
    clean_sev = _clean_opt(severity, 40)
    clean_dept = _clean_opt(department_id, 40)

    events = store.query_calendar_events(
        event_date=clean_date,
        event_type=clean_etype,
        department_id=clean_dept,
    )
    signals = store.query_external_signals(
        signal_type=clean_stype,
        severity=clean_sev,
        department_id=clean_dept,
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "event_date": clean_date,
            "event_type": clean_etype,
            "signal_type": clean_stype,
            "severity": clean_sev,
            "department_id": clean_dept,
        },
        "event_count": len(events),
        "calendar_events": events,
        "signal_count": len(signals),
        "external_signals": signals,
        "bigquery_metadata": build_bq_metadata(
            ["fact_store_calendar_events", "fact_external_signals"],
            len(events) + len(signals),
            cfg,
        ),
    }


def get_customer_feedback(
    department_id: str | None = None,
    channel: str | None = None,
    sentiment: str | None = None,
    max_rating: int | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Retrieve Store #2154 customer feedback verbatims, ratings, sentiment, and resolution status.

    Args:
        department_id: Optional department filter (e.g. 'DEPT-10', 'DEPT-OPD').
        channel: Optional feedback channel filter (e.g. 'ACC_POST_VISIT_SURVEY', 'OPD_5STAR_APP', 'IN_STORE_RECEIPT_SURVEY').
        sentiment: Optional sentiment filter (e.g. 'NEGATIVE', 'NEUTRAL', 'POSITIVE').
        max_rating: Optional inclusive maximum star rating filter (integer from 1 to 5).
        query: Optional text search across topic tags, customer verbatims, and SKU references.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_dept = _clean_opt(department_id, 40)
    clean_chan = _clean_opt(channel, 60)
    clean_sent = _clean_opt(sentiment, 40)
    clean_query = _clean_opt(query, 200) or ""

    rating_val: int | None = None
    if max_rating is not None:
        if isinstance(max_rating, bool):
            raise ValueError("max_rating must be an integer between 1 and 5.")
        try:
            rating_val = int(max_rating)
        except (TypeError, ValueError) as exc:
            raise ValueError("max_rating must be an integer between 1 and 5.") from exc
        if not (1 <= rating_val <= 5):
            raise ValueError("max_rating must be between 1 and 5.")

    feedback = store.query_customer_feedback(
        department_id=clean_dept,
        channel=clean_chan,
        sentiment=clean_sent,
        max_rating=rating_val,
        query=clean_query,
    )

    return {
        "store_id": cfg.store_id,
        "filters": {
            "department_id": clean_dept,
            "channel": clean_chan,
            "sentiment": clean_sent,
            "max_rating": rating_val,
            "query": clean_query,
        },
        "count": len(feedback),
        "customer_feedback": feedback,
        "bigquery_metadata": build_bq_metadata(
            ["fact_customer_feedback"], len(feedback), cfg
        ),
    }
