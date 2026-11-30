"""Two-step governed retail price adjustment action tool (OW-POL-PRC-305)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import secrets
import time
from typing import Any

from walmart_ops_mcp.config import get_settings
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.models import build_bq_metadata

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_VALID_PRICE_REASON_CODES: frozenset[str] = frozenset(
    {
        "COMPETITOR_MATCH",
        "CVP_MARKDOWN",
        "ROLLBACK",
        "DAMAGED_PACKAGING",
        "APPOINTMENT_PRICE_MATCH",
    }
)
_PRICE_ESCALATION_THRESHOLD_PCT: float = 15.0
_PRICE_PREVIEW_TTL_SECONDS: float = 900.0
_MAX_PENDING_PREVIEWS: int = 200
_PENDING_PRICE_PREVIEWS: dict[str, dict[str, Any]] = {}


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


def _prune_expired_price_previews(now_mono: float) -> None:
    expired = [
        tok
        for tok, entry in _PENDING_PRICE_PREVIEWS.items()
        if (now_mono - float(entry["created_mono"])) > _PRICE_PREVIEW_TTL_SECONDS
    ]
    for tok in expired:
        _PENDING_PRICE_PREVIEWS.pop(tok, None)
    while len(_PENDING_PRICE_PREVIEWS) >= _MAX_PENDING_PREVIEWS:
        oldest = min(_PENDING_PRICE_PREVIEWS, key=lambda k: float(_PENDING_PRICE_PREVIEWS[k]["created_mono"]))
        _PENDING_PRICE_PREVIEWS.pop(oldest, None)


def change_product_price(
    product_name: str,
    new_price_usd: float,
    reason_code: str | None = None,
    reason_notes: str | None = None,
    sku_id: str | None = None,
    department_id: str | None = None,
    effective_immediately: bool = True,
    market_manager_approval_id: str | None = None,
    confirm: bool = False,
    confirmation_token: str | None = None,
) -> dict[str, Any]:
    """Two-step governed retail price adjustment workflow for Store #2154 POS and shelf labels (OW-POL-PRC-305).

    Step 1 (`confirm=False`, default): Validates required details (`reason_code`, `reason_notes`, and
    `market_manager_approval_id` for price reductions > 15.0% on catalog SKUs). Returns `status='needs_input'`
    with `missing_fields` if required details are absent; otherwise returns `status='pending_confirmation'`
    with a price-delta preview and a single-use `confirmation_token` without mutating store data.

    Step 2 (`confirm=True` with `confirmation_token`): Verifies the token matches the previewed adjustment,
    updates `retail_price_usd` in `dim_skus` when matched, and returns `status='applied'`.

    Args:
        product_name: Product name or description (e.g. 'Goodyear Wrangler 265/70R17' or any store item).
        new_price_usd: New retail price in USD (must be > 0 and <= 50000).
        reason_code: Required category ('COMPETITOR_MATCH', 'CVP_MARKDOWN', 'ROLLBACK', 'DAMAGED_PACKAGING', 'APPOINTMENT_PRICE_MATCH').
        reason_notes: Required brief justification/evidence (e.g. competitor store/price, damage note, or appointment ID).
        sku_id: Optional SKU ID if known (e.g. 'SKU-551048291').
        department_id: Optional department ID (e.g. 'DEPT-10', 'DEPT-92').
        effective_immediately: When True, publishes immediately to store POS registers and shelf labels.
        market_manager_approval_id: Required when reducing a matched SKU's retail price by more than 15.0%.
        confirm: Must be False for the initial preview step and True (with `confirmation_token`) to commit.
        confirmation_token: Single-use token returned by the `confirm=False` preview step.
    """
    cfg = get_settings()
    store = get_store(cfg)

    clean_name = _clean_req(product_name, "product_name", 200)
    clean_sku = _clean_opt(sku_id, "sku_id", 60)
    clean_dept = _clean_opt(department_id, "department_id", 40)
    clean_reason_code = _clean_opt(reason_code, "reason_code", 40)
    clean_reason_notes = _clean_opt(reason_notes, "reason_notes", 300)
    clean_mm_approval = _clean_opt(market_manager_approval_id, "market_manager_approval_id", 80)
    clean_token = _clean_opt(confirmation_token, "confirmation_token", 80)

    if isinstance(new_price_usd, bool):
        raise ValueError("new_price_usd must be a positive number.")
    try:
        price_val = round(float(new_price_usd), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError("new_price_usd must be a positive number.") from exc
    if price_val <= 0.0 or price_val > 50000.0:
        raise ValueError("new_price_usd must be greater than 0 and at most 50000.00.")

    reason_code_norm: str | None = None
    if clean_reason_code is not None:
        reason_code_norm = clean_reason_code.upper()
        if reason_code_norm not in _VALID_PRICE_REASON_CODES:
            valid_list = ", ".join(sorted(_VALID_PRICE_REASON_CODES))
            raise ValueError(f"reason_code must be one of: {valid_list}.")

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_mono = time.monotonic()
    _prune_expired_price_previews(now_mono)

    matched = _find_matching_sku(store, clean_sku, clean_name)

    previous_price: float | None = None
    price_delta_usd: float | None = None
    price_delta_pct: float | None = None
    resolved_name = clean_name
    resolved_dept = clean_dept.upper() if clean_dept else "STOREWIDE"
    catalog_match = "ad_hoc_store_item"

    if matched is not None:
        previous_price = float(matched["retail_price_usd"])
        price_delta_usd = round(price_val - previous_price, 2)
        if previous_price > 0:
            price_delta_pct = round(((price_val - previous_price) / previous_price) * 100.0, 2)
        resolved_sku_id = str(matched["sku_id"])
        resolved_name = str(matched["product_name"])
        resolved_dept = str(matched["department_id"])
        catalog_match = "matched_dim_skus"
    else:
        resolved_sku_id = clean_sku.upper() if clean_sku else ""

    requires_mm_approval = bool(
        price_delta_pct is not None and price_delta_pct < -_PRICE_ESCALATION_THRESHOLD_PCT
    )

    missing_fields: list[str] = []
    if reason_code_norm is None:
        missing_fields.append("reason_code")
    if clean_reason_notes is None:
        missing_fields.append("reason_notes")
    if requires_mm_approval and clean_mm_approval is None:
        missing_fields.append("market_manager_approval_id")

    if missing_fields:
        return {
            "status": "needs_input",
            "store_id": cfg.store_id,
            "policy_sop_id": "OW-POL-PRC-305",
            "missing_fields": missing_fields,
            "valid_reason_codes": sorted(_VALID_PRICE_REASON_CODES),
            "requires_market_manager_approval": requires_mm_approval,
            "sku_lookup": {
                "sku_id": resolved_sku_id or None,
                "product_name": resolved_name,
                "department_id": resolved_dept,
                "previous_price_usd": previous_price,
                "new_price_usd": price_val,
                "price_delta_usd": price_delta_usd,
                "price_delta_pct": price_delta_pct,
                "catalog_match": catalog_match,
            },
            "next_step": (
                "Collect the missing required details from the Store Manager, then call "
                "change_product_price with confirm=False to generate a confirmation preview."
            ),
            "bigquery_metadata": build_bq_metadata(["dim_skus"], 1 if matched else 0, cfg),
        }

    fingerprint = (
        cfg.store_id,
        resolved_sku_id or None,
        resolved_name.lower(),
        resolved_dept,
        price_val,
        reason_code_norm,
        clean_reason_notes,
        bool(effective_immediately),
        clean_mm_approval,
    )

    if not confirm:
        preview_sku_id = resolved_sku_id or f"ITEM-{cfg.store_id}-{secrets.token_hex(3).upper()}"
        token = f"PRC-CONF-{secrets.token_hex(4).upper()}"
        _PENDING_PRICE_PREVIEWS[token] = {
            "fingerprint": fingerprint,
            "resolved_sku_id": preview_sku_id,
            "created_mono": now_mono,
        }
        preview = {
            "sku_id": preview_sku_id,
            "product_name": resolved_name,
            "department_id": resolved_dept,
            "previous_price_usd": previous_price,
            "new_price_usd": price_val,
            "price_delta_usd": price_delta_usd,
            "price_delta_pct": price_delta_pct,
            "reason_code": reason_code_norm,
            "reason_notes": clean_reason_notes,
            "effective_immediately": bool(effective_immediately),
            "pos_sync_target": "PUBLISHED_TO_ESL_AND_POS" if effective_immediately else "SCHEDULED_NEXT_PRICE_BATCH",
            "requires_market_manager_approval": requires_mm_approval,
            "market_manager_approval_id": clean_mm_approval,
            "catalog_match": catalog_match,
        }
        return {
            "status": "pending_confirmation",
            "store_id": cfg.store_id,
            "policy_sop_id": "OW-POL-PRC-305",
            "confirmation_token": token,
            "expires_in_seconds": int(_PRICE_PREVIEW_TTL_SECONDS),
            "preview": preview,
            "next_step": (
                "Present this price adjustment preview to the Store Manager and ask for explicit confirmation. "
                "After confirmation, call change_product_price with confirm=True and this confirmation_token."
            ),
            "bigquery_metadata": build_bq_metadata(["dim_skus"], 1 if matched else 0, cfg),
        }

    if not clean_token or clean_token not in _PENDING_PRICE_PREVIEWS:
        raise ValueError(
            "Valid confirmation_token from a confirm=False preview is required before submitting a price change."
        )
    pending = _PENDING_PRICE_PREVIEWS[clean_token]
    if pending["fingerprint"] != fingerprint:
        raise ValueError(
            "confirmation_token does not match the submitted price adjustment details; re-run preview with confirm=False."
        )
    _PENDING_PRICE_PREVIEWS.pop(clean_token, None)

    final_sku_id = str(pending["resolved_sku_id"])
    if matched is not None:
        store.update_sku_price(final_sku_id, price_val)

    record = {
        "price_change_id": f"PRC-{cfg.store_id}-{secrets.token_hex(3).upper()}",
        "applied_at": now_iso,
        "sku_id": final_sku_id,
        "product_name": resolved_name,
        "department_id": resolved_dept,
        "previous_price_usd": previous_price,
        "new_price_usd": price_val,
        "price_delta_usd": price_delta_usd,
        "price_delta_pct": price_delta_pct,
        "reason_code": reason_code_norm,
        "reason_notes": clean_reason_notes,
        "market_manager_approval_id": clean_mm_approval,
        "policy_sop_id": "OW-POL-PRC-305",
        "effective_immediately": bool(effective_immediately),
        "pos_sync_status": "PUBLISHED_TO_ESL_AND_POS" if effective_immediately else "SCHEDULED_NEXT_PRICE_BATCH",
        "catalog_match": catalog_match,
    }
    return {
        "status": "applied",
        "store_id": cfg.store_id,
        "price_change": record,
        "confirmation_message": f"Price for {resolved_name} updated to ${price_val:.2f} at Store #{cfg.store_id}.",
        "bigquery_metadata": build_bq_metadata(["dim_skus"], 1, cfg),
    }
