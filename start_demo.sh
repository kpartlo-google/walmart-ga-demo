#!/usr/bin/env bash
# Walmart Store #2154 Operations MCP Server & Presenter Run-of-Show Launcher
# Dynamically probes open loopback ports, synchronizes CORS, and runs hot-reload dev servers.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

if [[ ! -x ".venv/bin/python" ]]; then
  echo "[setup] Creating virtual environment (.venv) via uv..."
  uv venv .venv
  echo "[setup] Installing walmart-store-ops-mcp with .[dev,bigquery]..."
  uv pip install --python .venv/bin/python -e ".[dev,bigquery]"
elif ! ".venv/bin/python" -c "import fastmcp, walmart_ops_mcp" >/dev/null 2>&1; then
  echo "[setup] Syncing editable dependencies into .venv..."
  uv pip install --python .venv/bin/python -e ".[dev,bigquery]"
fi

BACKEND_DEFAULT_PORT="${BACKEND_DEFAULT_PORT:-8080}"
FRONTEND_DEFAULT_PORT="${FRONTEND_DEFAULT_PORT:-5173}"

is_port_free() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    if lsof -Pi :"${port}" -sTCP:LISTEN -t >/dev/null 2>&1; then
      return 1
    fi
  fi
  ".venv/bin/python" - "${port}" <<'PYEOF'
import errno, socket, sys
port = int(sys.argv[1])
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s4:
    try:
        s4.bind(("127.0.0.1", port))
    except OSError:
        sys.exit(1)
try:
    s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
except OSError as exc:
    sys.exit(0 if exc.errno in (errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT) else 1)
with s6:
    try:
        s6.bind(("::1", port))
    except OSError as exc:
        if exc.errno != errno.EADDRNOTAVAIL:
            sys.exit(1)
sys.exit(0)
PYEOF
}

find_free_port() {
  local port="$1"
  local exclude="${2:-}"
  while (( port <= 65535 )); do
    if [[ "${port}" != "${exclude}" ]] && is_port_free "${port}"; then
      echo "${port}"
      return 0
    fi
    ((port++))
  done
  echo "ERROR: Unable to find an open loopback port starting from $1" >&2
  return 1
}

BACKEND_PORT="$(find_free_port "${BACKEND_DEFAULT_PORT}" "")"
FRONTEND_PORT="$(find_free_port "${FRONTEND_DEFAULT_PORT}" "${BACKEND_PORT}")"

export BACKEND_PORT
export FRONTEND_PORT
export HOST="127.0.0.1"
export PORT="${BACKEND_PORT}"
export MCP_TRANSPORT="sse"
export BACKEND="${BACKEND:-local}"
export CORS_ALLOWED_ORIGINS="http://127.0.0.1:${FRONTEND_PORT},http://localhost:${FRONTEND_PORT}"

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  trap - INT TERM EXIT
  echo ""
  echo "[shutdown] Stopping Walmart Store #2154 local demo services..."
  for pid in "${BACKEND_PID}" "${FRONTEND_PID}"; do
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      wait "${pid}" 2>/dev/null || true
    fi
  done
}
trap cleanup INT TERM EXIT

if [[ -x ".venv/bin/watchfiles" ]]; then
  ".venv/bin/watchfiles" --filter python \
    ".venv/bin/python -m walmart_ops_mcp.server --transport sse --port ${BACKEND_PORT} --host 127.0.0.1" \
    walmart_ops_mcp &
  BACKEND_PID=$!
else
  (
    calc_sum() { find walmart_ops_mcp -name '*.py' -exec cksum {} + 2>/dev/null | cksum; }
    last_sum="$(calc_sum)"
    while true; do
      ".venv/bin/python" -m walmart_ops_mcp.server --transport sse --port "${BACKEND_PORT}" --host 127.0.0.1 &
      srv_pid=$!
      trap 'kill "${srv_pid}" 2>/dev/null || true; exit 0' INT TERM
      while kill -0 "${srv_pid}" 2>/dev/null; do
        sleep 2
        next_sum="$(calc_sum)"
        if [[ "${next_sum}" != "${last_sum}" ]]; then
          last_sum="${next_sum}"
          echo "[reload] Change detected in walmart_ops_mcp/ — restarting MCP server..."
          kill "${srv_pid}" 2>/dev/null || true
          wait "${srv_pid}" 2>/dev/null || true
          break
        fi
      done
    done
  ) &
  BACKEND_PID=$!
fi

".venv/bin/python" -m http.server "${FRONTEND_PORT}" --bind 127.0.0.1 >/dev/null 2>&1 &
FRONTEND_PID=$!

cat <<EOF

================================================================================
  WALMART SUPERCENTER #2154 • GEMINI ENTERPRISE MCP DEMO (LOCAL DEV)
================================================================================
  Data Backend Mode     : ${BACKEND}
  MCP Health Check      : http://127.0.0.1:${BACKEND_PORT}/health
  MCP SSE Endpoint      : http://127.0.0.1:${BACKEND_PORT}/sse
  MCP Streamable HTTP   : http://127.0.0.1:${BACKEND_PORT}/mcp
  EBC Run of Show UI    : http://127.0.0.1:${FRONTEND_PORT}/walmart_demo_run_of_show.html
  Allowed CORS Origins  : ${CORS_ALLOWED_ORIGINS}
================================================================================
  Press Ctrl+C to stop both processes cleanly.
EOF

wait
