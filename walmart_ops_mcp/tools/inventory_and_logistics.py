"""Read-only SKU inventory catalog, relationship graph, and inbound truck manifest tools."""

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


def search_skus(
    query: str = "",
    department_id: str | None = None,
    sku_ids: list[str] | None = None,
    include_related: bool = True,
) -> dict[str, Any]:
    """Search Store #2154 item catalog, bin/floor/reserved/in-transit inventory, and related SKUs.

    Searches across SKU ID, Walmart item number, UPC, product name, brand, subcategory, and
    technical specification details (e.g. tire size '265/70R17' or battery group 'H6').

    Args:
        query: Optional text or spec search (e.g. '265/70R17', 'Goodyear', 'EverStart').
        department_id: Optional department filter (e.g. 'DEPT-10').
        sku_ids: Optional explicit list of SKU IDs to retrieve (e.g. ['SKU-551048291']).
        include_related: When True, attaches directional substitute/attachment edges from sku_relationship_graph.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_query = _clean_opt(query, 200) or ""
    clean_dept = _clean_opt(department_id, 40)

    normalized_ids: list[str] | None = None
    if sku_ids is not None:
        if isinstance(sku_ids, str):
            raw_list = [part.strip() for part in sku_ids.split(",") if part.strip()]
        else:
            raw_list = [str(item).strip() for item in sku_ids if str(item).strip()]
        if len(raw_list) > 50:
            raise ValueError("sku_ids cannot exceed 50 items per request.")
        normalized_ids = raw_list

    rows = store.query_skus(
        query=clean_query,
        department_id=clean_dept,
        sku_ids=normalized_ids,
    )

    tables = ["dim_skus"]
    total_rows = len(rows)
    if include_related:
        tables.append("sku_relationship_graph")
        rels_map = store.query_sku_relationships([str(r["sku_id"]) for r in rows]) if rows else {}
        total_rows += sum(len(edges) for edges in rels_map.values())
        skus = [{**r, "related_skus": rels_map.get(str(r["sku_id"]), [])} for r in rows]
    else:
        skus = [dict(r) for r in rows]

    return {
        "store_id": cfg.store_id,
        "filters": {
            "query": clean_query,
            "department_id": clean_dept,
            "sku_ids": normalized_ids,
            "include_related": bool(include_related),
        },
        "count": len(skus),
        "skus": skus,
        "bigquery_metadata": build_bq_metadata(tables, total_rows, cfg),
    }


def get_inbound_truck_manifests(
    trailer_id: str | None = None,
    freight_type: str | None = None,
    unload_status: str | None = None,
    sku_id: str | None = None,
) -> dict[str, Any]:
    """Query Store #2154 Receiving dock trailers and pallet/SKU manifest lines.

    When `sku_id` is supplied, filters to inbound trailers carrying that SKU and returns
    full manifest line details (pallet IDs, case/unit quantities, dock doors, and staging priority).

    Args:
        trailer_id: Optional trailer ID filter (e.g. 'TRK-TDC-8841').
        freight_type: Optional freight type filter (e.g. 'TIRE_DC', 'HVDC_GROCERY', 'RDC_GM', 'FDD_COLD').
        unload_status: Optional status filter (e.g. 'AT_DOCK_UNLOADING', 'STAGED_AT_DOOR', 'IN_TRANSIT').
        sku_id: Optional SKU ID filter to locate trailers replenishing a specific item.
    """
    cfg = get_settings()
    store = get_store(cfg)
    clean_trailer = _clean_opt(trailer_id, 60)
    clean_freight = _clean_opt(freight_type, 60)
    clean_status = _clean_opt(unload_status, 60)
    clean_sku = _clean_opt(sku_id, 60)

    trucks = store.query_inbound_truck_manifests(
        trailer_id=clean_trailer,
        freight_type=clean_freight,
        unload_status=clean_status,
        sku_id=clean_sku,
    )
    line_count = sum(len(t.get("manifest_lines", [])) for t in trucks)

    return {
        "store_id": cfg.store_id,
        "filters": {
            "trailer_id": clean_trailer,
            "freight_type": clean_freight,
            "unload_status": clean_status,
            "sku_id": clean_sku,
        },
        "count": len(trucks),
        "trucks": trucks,
        "bigquery_metadata": build_bq_metadata(
            ["fact_inbound_trucks", "fact_truck_manifest_lines"],
            len(trucks) + line_count,
            cfg,
        ),
    }
