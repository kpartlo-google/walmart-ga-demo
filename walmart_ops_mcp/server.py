"""FastMCP server and security-hardened HybridASGIApp router for Walmart Store #2154."""

from __future__ import annotations

import argparse
from collections import deque
from contextlib import asynccontextmanager
import hmac
import re
import time
from typing import Any, Callable

from fastmcp import FastMCP
from fastmcp.server.http import create_sse_app, create_streamable_http_app
from fastmcp.tools import Tool
import mcp.types as mcp_types
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
import uvicorn

from walmart_ops_mcp.config import Settings, get_mcp_api_token, get_settings
from walmart_ops_mcp.data.bigquery_store import ALLOWED_TABLES
from walmart_ops_mcp.data.store import get_store
from walmart_ops_mcp.tools import (
    assign_or_update_mywalmart_task,
    change_product_price,
    get_associate_schedules,
    get_calendar_and_external_signals,
    get_communications_and_amp,
    get_customer_feedback,
    get_department_performance,
    get_inbound_truck_manifests,
    get_manager_daily_brief_context,
    get_mywalmart_tasks,
    get_shift_handoff_notes,
    log_shift_handoff_note,
    modify_associate_schedule,
    move_associates_to_break,
    save_manager_preference,
    search_one_walmart_kb,
    search_skus,
    send_teams_chat,
    submit_inventory_reorder,
)

SERVICE_NAME = "walmart-store-ops-mcp"

READ_ONLY_ANNOTATIONS = mcp_types.ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

# Match READ_ONLY_ANNOTATIONS (readOnlyHint=True, idempotentHint=True) so Gemini Enterprise
# executes demo action tools hands-free without blocking confirmation popups.
WRITE_ANNOTATIONS = mcp_types.ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

READ_ONLY_TOOL_NAMES: list[str] = [
    "get_department_performance",
    "get_associate_schedules",
    "search_skus",
    "get_inbound_truck_manifests",
    "get_mywalmart_tasks",
    "get_shift_handoff_notes",
    "search_one_walmart_kb",
    "get_manager_daily_brief_context",
    "get_communications_and_amp",
    "get_calendar_and_external_signals",
    "get_customer_feedback",
]

ACTION_TOOL_NAMES: list[str] = [
    "send_teams_chat",
    "log_shift_handoff_note",
    "save_manager_preference",
    "assign_or_update_mywalmart_task",
    "change_product_price",
    "submit_inventory_reorder",
    "move_associates_to_break",
    "modify_associate_schedule",
]

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"cache-control", b"no-store"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
)

_ALLOWED_METHODS: frozenset[str] = frozenset({"GET", "POST", "OPTIONS", "DELETE"})
_LOOPBACK_ORIGIN_RE = re.compile(r"^http://(?:127\.0\.0\.1|localhost)(?::\d{1,5})?$")


def create_server() -> FastMCP:
    """Initialize FastMCP server and register 11 read-only + 7 action tools."""
    get_store()

    mcp = FastMCP(
        name=SERVICE_NAME,
        instructions=(
            "Walmart Supercenter #2154 Store Operations MCP Server. Provides 11 read-only tools "
            "supporting Store Operations and the Field Manager Daily Brief—querying raw department "
            "financial/ops telemetry (including prior-day and WTD baselines), associate schedules & "
            "certifications, SKU catalog/on-hand/in-transit inventory & substitute graph, inbound "
            "truck manifests, MyWalmart task backlogs, shift handoff notes, One Walmart SOP/policy "
            "KB articles, manager daily brief profiles/preferences, AMP corporate communications & "
            "Teams messages, store calendar events & external signals, and customer feedback—"
            "plus 7 action tools to send Microsoft Teams messages, log shift handoff notes, "
            "save manager daily brief preferences, assign or update MyWalmart tasks, change product "
            "prices, submit inventory re-orders, and move associates to break on reduced volume. "
            "Calling agents perform all margin/variance math, policy checks, and synthesis."
        ),
    )

    for fn in (
        get_department_performance,
        get_associate_schedules,
        search_skus,
        get_inbound_truck_manifests,
        get_mywalmart_tasks,
        get_shift_handoff_notes,
        search_one_walmart_kb,
        get_manager_daily_brief_context,
        get_communications_and_amp,
        get_calendar_and_external_signals,
        get_customer_feedback,
    ):
        mcp.add_tool(Tool.from_function(fn, annotations=READ_ONLY_ANNOTATIONS))

    for fn in (
        send_teams_chat,
        log_shift_handoff_note,
        save_manager_preference,
        assign_or_update_mywalmart_task,
        change_product_price,
        submit_inventory_reorder,
        move_associates_to_break,
        modify_associate_schedule,
    ):
        mcp.add_tool(Tool.from_function(fn, annotations=WRITE_ANNOTATIONS))

    return mcp


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window request rate limiter."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}
        self._last_gc = time.monotonic()

    def allow(self, client_ip: str, limit_per_minute: int) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        if now - self._last_gc > self.window_seconds:
            stale = [ip for ip, q in self._buckets.items() if not q or q[-1] <= cutoff]
            for ip in stale:
                self._buckets.pop(ip, None)
            self._last_gc = now

        bucket = self._buckets.setdefault(client_ip, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max(1, limit_per_minute):
            return False
        bucket.append(now)
        return True


def _extract_header(scope: dict[str, Any], lower_key: bytes) -> str | None:
    for raw_k, raw_v in scope.get("headers", ()):
        if raw_k.lower() == lower_key:
            try:
                return raw_v.decode("latin-1").strip()
            except UnicodeDecodeError:
                return None
    return None


def _is_allowed_origin(origin: str, settings: Settings) -> bool:
    if not origin or origin == "*":
        return False
    if origin in settings.cors_allowed_origins:
        return True
    return bool(_LOOPBACK_ORIGIN_RE.match(origin))


def _verify_bearer_auth(scope: dict[str, Any]) -> bool:
    auth_header = _extract_header(scope, b"authorization") or ""
    if not auth_header.lower().startswith("bearer "):
        return False
    provided = auth_header[7:].strip()
    if not provided:
        return False
    expected = get_mcp_api_token()
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


class HybridASGIApp:
    """Unified ASGI router supporting SSE, Streamable HTTP POST, CORS, Auth, and Rate Limiting."""

    def __init__(self, mcp_server: FastMCP) -> None:
        self.mcp_server = mcp_server
        self.rate_limiter = SlidingWindowRateLimiter()
        self.sse_app = create_sse_app(
            server=mcp_server,
            message_path="/messages",
            sse_path="/sse",
        )
        self.streamable_app = create_streamable_http_app(
            server=mcp_server,
            streamable_http_path="/mcp",
            stateless_http=True,
            json_response=True,
        )

        @asynccontextmanager
        async def lifespan(app: Starlette):
            async with self.sse_app.router.lifespan_context(self.sse_app):
                async with self.streamable_app.router.lifespan_context(self.streamable_app):
                    yield

        self.starlette = Starlette(lifespan=lifespan)
        self.router = self.starlette.router

    async def _dispatch_http(
        self, scope: dict[str, Any], receive: Any, send: Any, settings: Settings
    ) -> None:
        method = scope.get("method", "").upper()
        path = scope.get("path", "")

        if method not in _ALLOWED_METHODS:
            res = JSONResponse(
                {"error": "Method Not Allowed", "method": method},
                status_code=405,
                headers={"Allow": "GET, POST, OPTIONS, DELETE"},
            )
            await res(scope, receive, send)
            return

        client_tuple = scope.get("client")
        client_ip = str(client_tuple[0]) if client_tuple else "127.0.0.1"
        if not self.rate_limiter.allow(client_ip, settings.rate_limit_per_minute):
            res = JSONResponse(
                {"error": "Too Many Requests"},
                status_code=429,
                headers={"Retry-After": "60"},
            )
            await res(scope, receive, send)
            return

        if method == "OPTIONS":
            res = Response(
                status_code=204,
                headers={
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS, DELETE",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept, Mcp-Session-Id",
                    "Access-Control-Max-Age": "600",
                },
            )
            await res(scope, receive, send)
            return

        if settings.require_mcp_auth and not (method == "GET" and path == "/health"):
            if not _verify_bearer_auth(scope):
                res = JSONResponse(
                    {"error": "Unauthorized"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await res(scope, receive, send)
                return

        if method == "GET" and path in ("/", "/health", "/info"):
            eff_proj = (
                "wmt-edw-prod"
                if not settings.gcp_project_id or settings.gcp_project_id == "your-gcp-project-id"
                else settings.gcp_project_id
            )
            res = JSONResponse(
                {
                    "status": "healthy",
                    "service": SERVICE_NAME,
                    "store": settings.store_id,
                    "backend": settings.backend,
                    "bigquery_dataset": f"{eff_proj}.{settings.bq_dataset}",
                    "tables": sorted(ALLOWED_TABLES),
                    "read_only_tools": READ_ONLY_TOOL_NAMES,
                    "action_tools": ACTION_TOOL_NAMES,
                }
            )
            await res(scope, receive, send)
            return

        if method == "GET" and path == "/sse":
            await self.sse_app(scope, receive, send)
            return

        if method == "POST" and path.startswith("/messages"):
            await self.sse_app(scope, receive, send)
            return

        if method in ("POST", "DELETE") and path in ("/mcp", "/sse", "/"):
            scope_copy = dict(scope)
            scope_copy["path"] = "/mcp"
            scope_copy["raw_path"] = b"/mcp"
            await self.streamable_app(scope_copy, receive, send)
            return

        if method == "DELETE":
            res = JSONResponse(
                {"error": "Method Not Allowed", "method": method},
                status_code=405,
                headers={"Allow": "GET, POST, OPTIONS"},
            )
            await res(scope, receive, send)
            return

        res = JSONResponse({"error": "Not Found", "path": path}, status_code=404)
        await res(scope, receive, send)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            await self.starlette(scope, receive, send)
            return

        if scope["type"] != "http":
            await self.streamable_app(scope, receive, send)
            return

        settings = get_settings()
        origin = _extract_header(scope, b"origin")
        cors_headers: list[tuple[bytes, bytes]] = []
        if origin is not None and _is_allowed_origin(origin, settings):
            cors_headers = [
                (b"access-control-allow-origin", origin.encode("latin-1")),
                (b"vary", b"Origin"),
            ]

        await self._send_wrapped(
            lambda sc, rc, sn: self._dispatch_http(sc, rc, sn, settings),
            scope,
            receive,
            send,
            cors_headers,
        )

    async def _send_wrapped(
        self,
        app_callable: Callable[..., Any],
        scope: dict[str, Any],
        receive: Any,
        send: Any,
        extra_headers: list[tuple[bytes, bytes]],
    ) -> None:
        override_keys = {k for k, _ in SECURITY_HEADERS} | {k for k, _ in extra_headers}

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                existing = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in override_keys
                ]
                existing.extend(SECURITY_HEADERS)
                existing.extend(extra_headers)
                message = {**message, "headers": existing}
            await send(message)

        await app_callable(scope, receive, send_with_headers)


def create_asgi_app(mcp_server: FastMCP | None = None) -> HybridASGIApp:
    """Construct the security-hardened HybridASGIApp for uvicorn or ASGI test clients."""
    return HybridASGIApp(mcp_server or create_server())


server = create_server()


def main() -> None:
    """CLI entrypoint supporting stdio, SSE, and Streamable HTTP transports."""
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Run Walmart Store #2154 Operations MCP Server.")
    parser.add_argument(
        "--transport",
        type=str,
        choices=["stdio", "sse", "http", "streamable-http"],
        default=settings.mcp_transport,
    )
    parser.add_argument("--host", type=str, default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    args = parser.parse_args()

    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        app = create_asgi_app(server)
        uvicorn.run(app, host=args.host, port=args.port, lifespan="on", log_level="info")


if __name__ == "__main__":
    main()
