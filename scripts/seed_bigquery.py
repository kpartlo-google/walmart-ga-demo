#!/usr/bin/env python3
"""Seed all 16 Walmart Store #2154 operational tables into Google BigQuery.

Imports `TABLE_SPECS` from `scripts.bigquery_table_specs` (backed by
`walmart_ops_mcp.data`) and loads every table cleanly with
`LoadJobConfig(write_disposition="WRITE_TRUNCATE")`.

Usage:
  ./scripts/seed_bigquery.py --dry-run
  GCP_PROJECT_ID="my-project" ./scripts/seed_bigquery.py
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.bigquery_table_specs import TABLE_SPECS  # noqa: E402
from walmart_ops_mcp.data.date_shift import current_store_date, shift_table_rows  # noqa: E402
from walmart_ops_mcp.data.warehouse_catalog import ALLOWED_TABLES, TABLE_COLUMNS  # noqa: E402

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
SAFE_DATASET_RE = re.compile(r"^[A-Za-z0-9_]+$")


def validate_seed_alignment() -> int:
    """Verify every canonical seed dictionary matches its BigQuery column schema and catalog."""
    spec_tables = {table_name for table_name, _, _ in TABLE_SPECS}
    if spec_tables != ALLOWED_TABLES:
        raise ValueError(
            f"Table catalog drift: missing={sorted(ALLOWED_TABLES - spec_tables)}, "
            f"extra={sorted(spec_tables - ALLOWED_TABLES)}"
        )

    total_rows = 0
    for table_name, rows, col_specs in TABLE_SPECS:
        if not rows:
            raise ValueError(f"Seed list for {table_name} is empty.")
        spec_cols = tuple(col_name for col_name, _, _ in col_specs)
        catalog_cols = TABLE_COLUMNS[table_name]
        if spec_cols != catalog_cols:
            raise ValueError(
                f"Column order/name drift in {table_name}: spec={spec_cols}, catalog={catalog_cols}"
            )
        expected_cols = set(spec_cols)
        required_cols = {col_name for col_name, _, mode in col_specs if mode == "REQUIRED"}
        for idx, row in enumerate(rows):
            extra = set(row.keys()) - expected_cols
            missing = expected_cols - set(row.keys())
            if extra or missing:
                raise ValueError(
                    f"Schema mismatch in {table_name}[{idx}]: extra={extra}, missing={missing}"
                )
            for req_col in required_cols:
                if row.get(req_col) is None:
                    raise ValueError(f"Null value in REQUIRED column {table_name}.{req_col}[{idx}]")
        total_rows += len(rows)
    return total_rows


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser for BigQuery dry-run validation and seeding."""
    parser = argparse.ArgumentParser(
        description="Seed Walmart Store #2154 tables into Google BigQuery (WRITE_TRUNCATE)."
    )
    parser.add_argument(
        "--project",
        default=os.environ.get("GCP_PROJECT_ID", "sobi-project-512819"),
        help="Google Cloud Project ID (defaults to GCP_PROJECT_ID or sobi-project-512819).",
    )
    parser.add_argument(
        "--dataset",
        default=os.environ.get("BQ_DATASET", "walmart_store_ops_2154"),
        help="BigQuery dataset ID (default: walmart_store_ops_2154).",
    )
    parser.add_argument(
        "--location",
        default=os.environ.get("GCP_REGION", "us-central1"),
        help="BigQuery dataset location (default: us-central1).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate schemas and print row counts per table without touching GCP.",
    )
    return parser


def main() -> int:
    """Validate table schemas and load all 16 Store #2154 tables into BigQuery."""
    args = build_parser().parse_args()
    total_rows = validate_seed_alignment()

    if args.dry_run:
        print(
            f"[DRY-RUN] Validated {len(TABLE_SPECS)} BigQuery tables "
            f"({total_rows} total rows) for dataset '{args.dataset}':"
        )
        for table_name, rows, col_specs in TABLE_SPECS:
            print(f"  - {table_name:<30} : {len(rows):>3} rows ({len(col_specs)} columns)")
        return 0

    project_id = args.project.strip()
    dataset_id = args.dataset.strip()
    location = args.location.strip()

    if not project_id or project_id == "your-gcp-project-id" or not SAFE_ID_RE.match(project_id):
        raise SystemExit("ERROR: Set a valid GCP_PROJECT_ID (or --project) before seeding.")
    if not SAFE_DATASET_RE.match(dataset_id):
        raise SystemExit("ERROR: BQ_DATASET must match ^[A-Za-z0-9_]+$.")
    if not SAFE_ID_RE.match(location):
        raise SystemExit("ERROR: GCP_REGION must match ^[A-Za-z0-9_-]+$.")

    try:
        from google.cloud import bigquery  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "ERROR: google-cloud-bigquery is not installed. Run: pip install '.[bigquery]'"
        ) from exc

    target_date = current_store_date()
    client = bigquery.Client(project=project_id, location=location)
    for table_name, rows, col_specs in TABLE_SPECS:
        shifted_rows = shift_table_rows(table_name, rows, target_date=target_date)
        table_ref = f"{project_id}.{dataset_id}.{table_name}"
        schema = [
            bigquery.SchemaField(col_name, col_type, mode=col_mode)
            for col_name, col_type, col_mode in col_specs
        ]
        job_config = bigquery.LoadJobConfig(
            schema=schema,
            write_disposition="WRITE_TRUNCATE",
        )
        load_job = client.load_table_from_json(shifted_rows, table_ref, job_config=job_config)
        load_job.result()
        print(f"[OK] Loaded {len(shifted_rows):>3} rows -> {table_ref} (WRITE_TRUNCATE, anchor={target_date.isoformat()})")

    print(
        f"[DONE] Seeded all {len(TABLE_SPECS)} tables ({total_rows} rows) into "
        f"{project_id}.{dataset_id} anchored to {target_date.isoformat()}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
