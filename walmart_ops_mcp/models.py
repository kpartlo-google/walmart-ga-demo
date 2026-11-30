"""BigQuery execution telemetry helpers and typed domain schemas for Store #2154."""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel, Field

from walmart_ops_mcp.config import Settings, get_settings


def build_bq_metadata(
    tables: list[str],
    row_count: int,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Construct realistic Google BigQuery execution metadata for MCP tool payloads."""
    cfg = settings if settings is not None else get_settings()
    raw_proj = (cfg.gcp_project_id or "").strip()
    eff_proj = (
        "wmt-edw-prod"
        if not raw_proj or raw_proj == "your-gcp-project-id"
        else raw_proj
    )
    safe_rows = max(0, int(row_count))
    normalized_tables = [t.strip() for t in tables if t and t.strip()]
    digest_input = f"{eff_proj}:{cfg.bq_dataset}:{cfg.store_id}:{','.join(normalized_tables)}:{safe_rows}"
    hash_hex = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()

    return {
        "warehouse": "Google BigQuery",
        "project_id": eff_proj,
        "dataset": cfg.bq_dataset,
        "execution_mode": (
            "live_bigquery"
            if cfg.backend == "bigquery"
            else "simulated_bigquery_local_mirror"
        ),
        "bq_job_id": f"bqjob_s{cfg.store_id}_{hash_hex[:10]}",
        "referenced_tables": [
            f"{eff_proj}.{cfg.bq_dataset}.{t}" for t in normalized_tables
        ],
        "rows_returned": safe_rows,
        "simulated_bytes_processed": max(4096, safe_rows * 640),
    }


class BigQueryMetadata(BaseModel):
    """Typed representation of BigQuery job telemetry returned in tool responses."""

    warehouse: str = "Google BigQuery"
    project_id: str
    dataset: str
    execution_mode: str
    bq_job_id: str
    referenced_tables: list[str] = Field(default_factory=list)
    rows_returned: int = Field(ge=0)
    simulated_bytes_processed: int = Field(ge=4096)
