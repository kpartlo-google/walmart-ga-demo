#!/usr/bin/env bash
# Provision Google BigQuery dataset and 16 operational tables for Store #2154.
# Usage:
#   GCP_PROJECT_ID="my-project" ./scripts/setup_bigquery.sh
#   GCP_PROJECT_ID="my-project" ./scripts/setup_bigquery.sh --dry-run

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SCHEMA_FILE="${REPO_ROOT}/schemas/bigquery_schema.sql"

DRY_RUN="false"
for arg in "$@"; do
  case "${arg}" in
    --dry-run) DRY_RUN="true" ;;
    -h|--help)
      echo "Usage: GCP_PROJECT_ID=<project> [GCP_REGION=us-central1] [BQ_DATASET=walmart_store_ops_2154] $0 [--dry-run]"
      exit 0
      ;;
    *)
      echo "ERROR: Unknown argument '${arg}'. Supported flags: --dry-run, --help" >&2
      exit 1
      ;;
  esac
done

GCP_PROJECT_ID="${GCP_PROJECT_ID:-sobi-project-512819}"
GCP_REGION="${GCP_REGION:-us-central1}"
BQ_DATASET="${BQ_DATASET:-walmart_store_ops_2154}"

SAFE_ID_REGEX='^[A-Za-z0-9_-]+$'
SAFE_DATASET_REGEX='^[A-Za-z0-9_]+$'

if [[ -z "${GCP_PROJECT_ID}" || "${GCP_PROJECT_ID}" == "your-gcp-project-id" ]]; then
  echo "ERROR: GCP_PROJECT_ID must be set to a valid Google Cloud project ID." >&2
  exit 1
fi

if [[ ! "${GCP_PROJECT_ID}" =~ ${SAFE_ID_REGEX} ]]; then
  echo "ERROR: GCP_PROJECT_ID contains invalid characters (expected ^[A-Za-z0-9_-]+$)." >&2
  exit 1
fi

if [[ ! "${GCP_REGION}" =~ ${SAFE_ID_REGEX} ]]; then
  echo "ERROR: GCP_REGION contains invalid characters (expected ^[A-Za-z0-9_-]+$)." >&2
  exit 1
fi

if [[ ! "${BQ_DATASET}" =~ ${SAFE_ID_REGEX} ]]; then
  echo "ERROR: BQ_DATASET contains invalid characters (expected ^[A-Za-z0-9_-]+$)." >&2
  exit 1
fi

if [[ ! "${BQ_DATASET}" =~ ${SAFE_DATASET_REGEX} ]]; then
  echo "ERROR: BigQuery dataset names only allow letters, numbers, and underscores (^[A-Za-z0-9_]+$)." >&2
  exit 1
fi

if [[ ! -f "${SCHEMA_FILE}" ]]; then
  echo "ERROR: Schema DDL file not found at ${SCHEMA_FILE}" >&2
  exit 1
fi

QUALIFIED_DATASET="\`${GCP_PROJECT_ID}.${BQ_DATASET}\`"
RENDERED_SQL="$(sed "s|\`walmart_store_ops_2154\`|${QUALIFIED_DATASET}|g" "${SCHEMA_FILE}")"

if [[ "${DRY_RUN}" == "true" ]]; then
  echo "[DRY-RUN] Validated BigQuery parameters:"
  echo "  Project : ${GCP_PROJECT_ID}"
  echo "  Region  : ${GCP_REGION}"
  echo "  Dataset : ${BQ_DATASET}"
  echo "[DRY-RUN] Rendered DDL preview (first 25 lines):"
  printf "%s\n" "${RENDERED_SQL}" | head -n 25
  exit 0
fi

echo "[1/2] Ensuring BigQuery dataset ${GCP_PROJECT_ID}:${BQ_DATASET} exists in ${GCP_REGION}..."
if ! bq --project_id="${GCP_PROJECT_ID}" show --dataset "${GCP_PROJECT_ID}:${BQ_DATASET}" >/dev/null 2>&1; then
  bq --project_id="${GCP_PROJECT_ID}" --location="${GCP_REGION}" mk -d \
    --description="Walmart Rogers Supercenter #2154 Store Operations Warehouse" \
    "${GCP_PROJECT_ID}:${BQ_DATASET}"
else
  echo "  Dataset ${GCP_PROJECT_ID}:${BQ_DATASET} already exists."
fi

echo "[2/2] Applying DDL from schemas/bigquery_schema.sql..."
bq --project_id="${GCP_PROJECT_ID}" --location="${GCP_REGION}" query \
  --use_legacy_sql=false \
  --nouse_cache \
  "${RENDERED_SQL}"

echo "[OK] Provisioned all 16 tables in ${GCP_PROJECT_ID}.${BQ_DATASET}."
