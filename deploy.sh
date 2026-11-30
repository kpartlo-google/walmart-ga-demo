#!/usr/bin/env bash
# One-command Google Cloud Run deployment for walmart-store-ops-mcp.
# Usage:
#   ./deploy.sh                    # Deploy Cloud Run service with BACKEND=local (SQLite mirror)
#   ./deploy.sh --with-bigquery    # Provision + seed BigQuery dataset walmart_store_ops_2154 & BACKEND=bigquery
#   ./deploy.sh --dry-run          # Print validated gcloud commands without executing
#
# Org-Policy Resilience (iam.allowedPolicyMemberDomains):
#   1) Grant roles/run.invoker to Gemini Enterprise service identity or user:
#      GEMINI_INVOKER_MEMBER="serviceAccount:service-<PROJECT_NUM>@gcp-sa-discoveryengine.iam.gserviceaccount.com" ./deploy.sh
#   2) Or disable Cloud Run Invoker IAM check (when permitted by project policy):
#      NO_INVOKER_IAM_CHECK=true ./deploy.sh

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

WITH_BIGQUERY="false"
DRY_RUN="false"

for arg in "$@"; do
  case "${arg}" in
    --with-bigquery) WITH_BIGQUERY="true" ;;
    --dry-run) DRY_RUN="true" ;;
    -h|--help) sed -n '2,12p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Unknown option: ${arg} (use --with-bigquery, --dry-run, or --help)" >&2; exit 1 ;;
  esac
done

SERVICE_NAME="${SERVICE_NAME:-walmart-store-ops-mcp}"
GCP_PROJECT_ID="sobi-project-512819"
GCP_REGION="${GCP_REGION:-us-central1}"
BQ_DATASET="${BQ_DATASET:-walmart_store_ops_2154}"
STORE_ID="${STORE_ID:-2154}"
BACKEND_MODE="${BACKEND:-local}"

if [[ -z "${GCP_PROJECT_ID}" || "${GCP_PROJECT_ID}" == "your-gcp-project-id" ]]; then
  echo "ERROR: Set GCP_PROJECT_ID=<your-project-id> before running deploy.sh." >&2
  exit 1
fi

run_cmd() {
  echo "+ $*"
  [[ "${DRY_RUN}" == "true" ]] || "$@"
}

if [[ "${WITH_BIGQUERY}" == "true" ]]; then
  BACKEND_MODE="bigquery"
  export GCP_PROJECT_ID GCP_REGION BQ_DATASET STORE_ID
  echo "[1/3] Provisioning BigQuery dataset ${GCP_PROJECT_ID}.${BQ_DATASET}..."
  run_cmd bash scripts/setup_bigquery.sh
  PY_BIN="python3"
  [[ -x ".venv/bin/python" ]] && PY_BIN=".venv/bin/python"
  echo "[2/3] Seeding deterministic Store #2154 tables into BigQuery..."
  run_cmd "${PY_BIN}" scripts/seed_bigquery.py
fi

AUTH_FLAG="--allow-unauthenticated"
if [[ -n "${GEMINI_INVOKER_MEMBER:-}" ]]; then
  AUTH_FLAG="--no-allow-unauthenticated"
elif [[ "${NO_INVOKER_IAM_CHECK:-false}" == "true" ]]; then
  AUTH_FLAG="--no-invoker-iam-check"
elif [[ "${ALLOW_UNAUTHENTICATED:-true}" != "true" ]]; then
  AUTH_FLAG="--no-allow-unauthenticated"
fi

ENV_VARS="BACKEND=${BACKEND_MODE},GCP_PROJECT_ID=${GCP_PROJECT_ID},GCP_REGION=${GCP_REGION},BQ_DATASET=${BQ_DATASET},STORE_ID=${STORE_ID},MCP_TRANSPORT=sse"
COMMON_FLAGS=(--source="." --project="${GCP_PROJECT_ID}" --region="${GCP_REGION}" --port="8080" --cpu="1" --memory="512Mi" --min-instances="${MIN_INSTANCES:-1}" --max-instances="5" --set-env-vars="${ENV_VARS}" --quiet)

echo "[deploy] Deploying ${SERVICE_NAME} to Cloud Run (${GCP_REGION}, project=${GCP_PROJECT_ID})..."
if ! run_cmd gcloud run deploy "${SERVICE_NAME}" "${COMMON_FLAGS[@]}" "${AUTH_FLAG}"; then
  echo "[org-policy] Retrying with --no-invoker-iam-check..."
  if ! run_cmd gcloud run deploy "${SERVICE_NAME}" "${COMMON_FLAGS[@]}" --no-invoker-iam-check; then
    echo "[org-policy] Retrying with --no-allow-unauthenticated..."
    run_cmd gcloud run deploy "${SERVICE_NAME}" "${COMMON_FLAGS[@]}" --no-allow-unauthenticated
  fi
fi

if [[ -n "${GEMINI_INVOKER_MEMBER:-}" ]]; then
  run_cmd gcloud run services add-iam-policy-binding "${SERVICE_NAME}" \
    --project="${GCP_PROJECT_ID}" --region="${GCP_REGION}" \
    --member="${GEMINI_INVOKER_MEMBER}" --role="roles/run.invoker" --quiet
fi

if [[ "${DRY_RUN}" != "true" ]]; then
  SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --project="${GCP_PROJECT_ID}" --region="${GCP_REGION}" --format='value(status.url)' --quiet)"
  printf "\nDeployed Cloud Run MCP Service : %s\n  Health : %s/health\n  SSE    : %s/sse\n  MCP    : %s/mcp\n" "${SERVICE_URL}" "${SERVICE_URL}" "${SERVICE_URL}" "${SERVICE_URL}"
fi
