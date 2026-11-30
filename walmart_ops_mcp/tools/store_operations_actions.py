"""Mutating store operations action tools (inventory re-orders, associate break flexing)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import secrets
from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata
from walmart_ops_mcp.tools.price_adjustment_actions import change_product_price

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_VALID_DELIVERY_PRIORITIES: frozenset[str] = frozenset(
    {"STANDARD", "EXPEDITED", "EMERGENCY_NEXT_TRUCK"}
)
_VALID_UOMS: frozenset[str] = frozenset({"UNITS", "CASES", "PALLETS"})
_VALID_BREAK_TYPES: frozenset[str] = frozenset(
    {"PAID_15_MIN_REST", "MEAL_BREAK_30_MIN", "MEAL_BREAK_60_MIN", "EARLY_BREAK_VOLUME_FLEX"}
)
_DEFAULT_BREAK_MINUTES: dict[str, int] = {
    "PAID_15_MIN_REST": 15,
    "EARLY_BREAK_VOLUME_FLEX": 15,
    "MEAL_BREAK_30_MIN": 30,
    "MEAL_BREAK_60_MIN": 60,
}


def _clean_opt(value: str | None, field_name: str, max_len: int = 120, allow_newlines: bool = False) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    if not allow_newlines and ("\r" in value or "\n" in value):
        raise ValueError(f"{field_name} must not contain newline characters.")
    if _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"{field_name} contains disallowed control characters.")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} cannot exceed {max_len} characters.")
    return cleaned or None


def _clean_req(value: str | None, field_name: str, max_len: int = 200, allow_newlines: bool = False) -> str:
    cleaned = _clean_opt(value, field_name, max_len=max_len, allow_newlines=allow_newlines)
    if not cleaned:
        raise ValueError(f"{field_name} must be a non-empty string.")
    return cleaned


def _find_matching_sku(store: Any, sku_id: str | None, product_name: str) -> dict[str, Any] | None:
    """Attempt to match an existing Store #2154 SKU by sku_id or product_name."""
    if sku_id:
        matches = store.query_skus(sku_ids=[sku_id])
        if matches:
            return matches[0]
    matches = store.query_skus(query=product_name)
    if matches:
        return matches[0]
    return None


def submit_inventory_reorder(
    product_name: str,
    order_quantity: int,
    sku_id: str | None = None,
    department_id: str | None = None,
    delivery_priority: str = "STANDARD",
    unit_of_measure: str = "UNITS",
    notes: str = "",
) -> dict[str, Any]:
    """Submit an inventory replenishment re-order for Store #2154 to regional Walmart DC allocation.

    Increments `in_transit_qty` in `dim_skus` when matched to a catalog SKU, and also accepts
    ad-hoc store item re-orders so managers can replenish any product cleanly.

    Args:
        product_name: Product name or item description to re-order.
        order_quantity: Positive integer quantity to order (1 to 50000).
        sku_id: Optional SKU ID if known (e.g. 'SKU-551048291').
        department_id: Optional department ID (e.g. 'DEPT-10', 'DEPT-92').
        delivery_priority: Delivery speed ('STANDARD', 'EXPEDITED', or 'EMERGENCY_NEXT_TRUCK').
        unit_of_measure: Quantity unit ('UNITS', 'CASES', or 'PALLETS').
        notes: Optional replenishment notes or event driver context.
    """
    cfg = get_settings()
    store = get_store(cfg)

    clean_name = _clean_req(product_name, "product_name", 200)
    clean_sku = _clean_opt(sku_id, "sku_id", 60)
    clean_dept = _clean_opt(department_id, "department_id", 40)
    clean_notes = _clean_opt(notes, "notes", 1000, allow_newlines=True) or ""

    if isinstance(order_quantity, bool):
        raise ValueError("order_quantity must be a positive integer.")
    try:
        qty_val = int(order_quantity)
    except (TypeError, ValueError) as exc:
        raise ValueError("order_quantity must be a positive integer.") from exc
    if qty_val < 1 or qty_val > 50000:
        raise ValueError("order_quantity must be between 1 and 50000.")

    prio_norm = (_clean_opt(delivery_priority, "delivery_priority", 40) or "STANDARD").upper()
    if prio_norm not in _VALID_DELIVERY_PRIORITIES:
        raise ValueError("delivery_priority must be one of: STANDARD, EXPEDITED, EMERGENCY_NEXT_TRUCK.")

    uom_norm = (_clean_opt(unit_of_measure, "unit_of_measure", 20) or "UNITS").upper()
    if uom_norm not in _VALID_UOMS:
        raise ValueError("unit_of_measure must be one of: UNITS, CASES, PALLETS.")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    matched = _find_matching_sku(store, clean_sku, clean_name)

    resolved_sku_id = clean_sku.upper() if clean_sku else f"ITEM-{cfg.store_id}-{secrets.token_hex(3).upper()}"
    resolved_name = clean_name
    resolved_dept = clean_dept.upper() if clean_dept else "STOREWIDE"
    updated_in_transit: int | None = None

    if matched is not None:
        resolved_sku_id = str(matched["sku_id"])
        resolved_name = str(matched["product_name"])
        resolved_dept = str(matched["department_id"])
        updated_row = store.increment_sku_in_transit(resolved_sku_id, qty_val)
        if updated_row is not None:
            updated_in_transit = int(updated_row["in_transit_qty"])

    eta_window = {
        "EMERGENCY_NEXT_TRUCK": "Next overnight DC dispatch (12–18 hours)",
        "EXPEDITED": "Priority regional DC wave (24 hours)",
        "STANDARD": "Next scheduled replenishment cycle (48 hours)",
    }[prio_norm]

    order = {
        "po_number": f"PO-{cfg.store_id}-{secrets.token_hex(3).upper()}",
        "submitted_at": now_iso,
        "sku_id": resolved_sku_id,
        "product_name": resolved_name,
        "department_id": resolved_dept,
        "order_quantity": qty_val,
        "unit_of_measure": uom_norm,
        "delivery_priority": prio_norm,
        "estimated_arrival_window": eta_window,
        "updated_in_transit_qty": updated_in_transit,
        "replenishment_status": "SUBMITTED_TO_REGIONAL_DC",
        "notes": clean_notes,
    }
    return {
        "status": "submitted",
        "store_id": cfg.store_id,
        "reorder": order,
        "confirmation_message": (
            f"Submitted {prio_norm.lower()} re-order ({order['po_number']}) for "
            f"{qty_val} {uom_norm.lower()} of {resolved_name}."
        ),
        "bigquery_metadata": build_bq_metadata(["dim_skus"], 1, cfg),
    }


def move_associates_to_break(
    associate_names_or_ids: list[str] | str,
    break_type: str = "PAID_15_MIN_REST",
    department_id: str | None = None,
    reason: str = "Reduced customer volume — proactive break rotation",
    duration_minutes: int | None = None,
) -> dict[str, Any]:
    """Move one or more clocked-in associates onto a rest or meal break during reduced volume.

    Updates matching associate records in `fact_associate_schedules` (`ON_BREAK` or `MEAL_BREAK`)
    and returns a structured break-rotation dispatch receipt.

    Args:
        associate_names_or_ids: Associate name(s) or ID(s) (e.g. ['Hannah Kim', 'ASC-2113'] or comma-separated string).
        break_type: Break category ('PAID_15_MIN_REST', 'MEAL_BREAK_30_MIN', 'MEAL_BREAK_60_MIN', 'EARLY_BREAK_VOLUME_FLEX').
        department_id: Optional department filter/context (e.g. 'DEPT-82', 'DEPT-09').
        reason: Operational justification (defaults to reduced customer volume rotation).
        duration_minutes: Optional duration in minutes (10 to 60); defaults based on `break_type`.
    """
    cfg = get_settings()
    store = get_store(cfg)

    if isinstance(associate_names_or_ids, str):
        raw_targets = [part.strip() for part in associate_names_or_ids.split(",") if part.strip()]
    elif isinstance(associate_names_or_ids, list):
        raw_targets = [str(item).strip() for item in associate_names_or_ids if str(item).strip()]
    else:
        raise ValueError("associate_names_or_ids must be a list of strings or a comma-separated string.")

    if not raw_targets or len(raw_targets) > 25:
        raise ValueError("Provide between 1 and 25 associate names or IDs.")

    cleaned_targets = [_clean_req(t, "associate_names_or_ids", 100) for t in raw_targets]
    clean_dept = _clean_opt(department_id, "department_id", 40)
    clean_reason = _clean_opt(reason, "reason", 300) or "Reduced customer volume — proactive break rotation"

    btype_norm = (_clean_opt(break_type, "break_type", 40) or "PAID_15_MIN_REST").upper()
    if btype_norm not in _VALID_BREAK_TYPES:
        raise ValueError(
            "break_type must be one of: PAID_15_MIN_REST, MEAL_BREAK_30_MIN, MEAL_BREAK_60_MIN, EARLY_BREAK_VOLUME_FLEX."
        )

    if duration_minutes is None:
        dur_val = _DEFAULT_BREAK_MINUTES[btype_norm]
    else:
        if isinstance(duration_minutes, bool):
            raise ValueError("duration_minutes must be an integer between 10 and 60.")
        try:
            dur_val = int(duration_minutes)
        except (TypeError, ValueError) as exc:
            raise ValueError("duration_minutes must be an integer between 10 and 60.") from exc
        if dur_val < 10 or dur_val > 60:
            raise ValueError("duration_minutes must be between 10 and 60.")

    new_status = "MEAL_BREAK" if "MEAL_BREAK" in btype_norm else "ON_BREAK"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    note_tag = f"Moved to {btype_norm} ({dur_val}m) at {now_iso}: {clean_reason}"

    updated_list: list[dict[str, Any]] = []
    for target in cleaned_targets:
        matches = store.query_associate_schedules(
            department_id=clean_dept,
            query=target,
        )
        if not matches and clean_dept:
            matches = store.query_associate_schedules(query=target)
        if matches:
            assoc = matches[0]
            updated_row = store.update_associate_break_status(
                str(assoc["associate_id"]), new_status, note_tag
            )
            updated_list.append(
                {
                    "associate_id": str(assoc["associate_id"]),
                    "full_name": str(assoc["full_name"]),
                    "home_department_id": str(assoc["home_department_id"]),
                    "previous_status": str(assoc["attendance_status"]),
                    "new_status": str((updated_row or assoc).get("attendance_status", new_status)),
                    "roster_match": "matched_schedule",
                }
            )
        else:
            updated_list.append(
                {
                    "associate_id": f"ASC-ADHOC-{secrets.token_hex(2).upper()}",
                    "full_name": target,
                    "home_department_id": clean_dept.upper() if clean_dept else "STOREWIDE",
                    "previous_status": "CLOCKED_IN",
                    "new_status": new_status,
                    "roster_match": "ad_hoc_associate",
                }
            )

    return {
        "status": "updated",
        "store_id": cfg.store_id,
        "dispatch_id": f"BRK-{cfg.store_id}-{secrets.token_hex(3).upper()}",
        "dispatched_at": now_iso,
        "break_type": btype_norm,
        "duration_minutes": dur_val,
        "reason": clean_reason,
        "count": len(updated_list),
        "associates_updated": updated_list,
        "bigquery_metadata": build_bq_metadata(["fact_associate_schedules"], len(updated_list), cfg),
    }
