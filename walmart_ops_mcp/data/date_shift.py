"""Dynamic date-anchoring utilities so Store #2154 demo data always aligns to today's date."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import os
import re
from typing import Any, Iterable
from zoneinfo import ZoneInfo

BASELINE_DEMO_DATE = date(2026, 11, 16)
STORE_TIMEZONE = ZoneInfo("America/Chicago")
STATIC_DATE_TABLES: frozenset[str] = frozenset(
    {"dim_one_walmart_kb", "dim_skus", "sku_relationship_graph"}
)

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def current_store_date() -> date:
    """Return Store #2154's current calendar date (America/Chicago), honoring DEMO_DATE_OVERRIDE."""
    override = os.environ.get("DEMO_DATE_OVERRIDE", "").strip()
    if override:
        try:
            return date.fromisoformat(override)
        except ValueError:
            pass
    return datetime.now(STORE_TIMEZONE).date()


def demo_date_delta_days(
    target_date: date | None = None,
    anchor_date: date = BASELINE_DEMO_DATE,
) -> int:
    """Return the signed day offset from `anchor_date` to `target_date` (defaults to today)."""
    resolved = target_date or current_store_date()
    return (resolved - anchor_date).days


def shift_iso_dates_in_text(text: str, delta_days: int) -> str:
    """Shift every valid YYYY-MM-DD substring inside `text` by `delta_days`."""
    if delta_days == 0 or not text:
        return text

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(1)
        try:
            parsed = date.fromisoformat(raw)
        except ValueError:
            return raw
        return (parsed + timedelta(days=delta_days)).isoformat()

    return _ISO_DATE_RE.sub(_replace, text)


def shift_value_dates(value: Any, delta_days: int) -> Any:
    """Recursively shift ISO dates inside strings, lists, and dicts by `delta_days`."""
    if delta_days == 0 or value is None:
        return value
    if isinstance(value, str):
        return shift_iso_dates_in_text(value, delta_days)
    if isinstance(value, list):
        return [shift_value_dates(item, delta_days) for item in value]
    if isinstance(value, dict):
        return {k: shift_value_dates(v, delta_days) for k, v in value.items()}
    return value


def shift_table_rows(
    table_name: str,
    rows: Iterable[dict[str, Any]],
    *,
    target_date: date | None = None,
    anchor_date: date = BASELINE_DEMO_DATE,
) -> list[dict[str, Any]]:
    """Return copies of `rows` with operational ISO dates shifted from `anchor_date` to `target_date`."""
    delta = demo_date_delta_days(target_date=target_date, anchor_date=anchor_date)
    if table_name in STATIC_DATE_TABLES or delta == 0:
        return [dict(r) for r in rows]
    return [shift_value_dates(dict(r), delta) for r in rows]
