"""Runtime configuration and multi-tier secret resolution for Walmart Store #2154 MCP Server."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_EPHEMERAL_MCP_TOKEN: str | None = None


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    stripped = raw.strip()
    return stripped if stripped else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes")


def _default_mcp_transport() -> str:
    default_transport = "sse" if "PORT" in os.environ else "stdio"
    return os.getenv("MCP_TRANSPORT", default_transport).strip().lower()


def _resolve_cors_origins(frontend_port: int | None = None) -> tuple[str, ...]:
    resolved_fe_port = frontend_port if frontend_port is not None else _env_int("FRONTEND_PORT", 5173)
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
    origins: list[str] = []
    if raw:
        for item in raw.split(","):
            candidate = item.strip()
            # Never permit wildcard '*' in CORS allow-lists.
            if candidate and candidate != "*" and candidate not in origins:
                origins.append(candidate)
    for loopback_origin in (
        f"http://127.0.0.1:{resolved_fe_port}",
        f"http://localhost:{resolved_fe_port}",
    ):
        if loopback_origin not in origins:
            origins.append(loopback_origin)
    return tuple(origins)


@dataclass(frozen=True)
class Settings:
    """Immutable configuration snapshot resolved from environment variables."""

    backend: str = field(default_factory=lambda: os.getenv("BACKEND", "local").strip().lower())
    sqlite_path: str = field(default_factory=lambda: os.getenv("SQLITE_PATH", ":memory:"))
    gcp_project_id: str = field(
        default_factory=lambda: _env_str("GCP_PROJECT_ID", "wmt-edw-prod")
    )
    bq_dataset: str = field(
        default_factory=lambda: _env_str("BQ_DATASET", "walmart_store_ops_2154")
    )
    store_id: str = field(default_factory=lambda: _env_str("STORE_ID", "2154"))
    host: str = field(default_factory=lambda: _env_str("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("PORT", 8080))
    frontend_port: int = field(default_factory=lambda: _env_int("FRONTEND_PORT", 5173))
    mcp_transport: str = field(default_factory=_default_mcp_transport)
    gemini_model: str = field(
        default_factory=lambda: _env_str("GEMINI_MODEL", "gemini-3.7-flash")
    )
    gemini_live_model: str = field(
        default_factory=lambda: _env_str(
            "GEMINI_LIVE_MODEL", "gemini-3.5-flash-lite-live-preview"
        )
    )
    cors_allowed_origins: tuple[str, ...] = field(default_factory=_resolve_cors_origins)
    rate_limit_per_minute: int = field(
        default_factory=lambda: _env_int("RATE_LIMIT_PER_MINUTE", 240)
    )
    require_mcp_auth: bool = field(
        default_factory=lambda: _env_bool("REQUIRE_MCP_AUTH", False)
    )


def get_settings() -> Settings:
    """Build a fresh Settings instance from the current process environment."""
    fe_port = _env_int("FRONTEND_PORT", 5173)
    return Settings(
        backend=os.getenv("BACKEND", "local").strip().lower() or "local",
        sqlite_path=os.getenv("SQLITE_PATH", ":memory:") or ":memory:",
        gcp_project_id=_env_str("GCP_PROJECT_ID", "wmt-edw-prod"),
        bq_dataset=_env_str("BQ_DATASET", "walmart_store_ops_2154"),
        store_id=_env_str("STORE_ID", "2154"),
        host=_env_str("HOST", "127.0.0.1"),
        port=_env_int("PORT", 8080),
        frontend_port=fe_port,
        mcp_transport=_default_mcp_transport(),
        gemini_model=_env_str("GEMINI_MODEL", "gemini-3.7-flash"),
        gemini_live_model=_env_str(
            "GEMINI_LIVE_MODEL", "gemini-3.5-flash-lite-live-preview"
        ),
        cors_allowed_origins=_resolve_cors_origins(fe_port),
        rate_limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", 240),
        require_mcp_auth=_env_bool("REQUIRE_MCP_AUTH", False),
    )


def get_mcp_api_token() -> str:
    """Resolve the MCP bearer token via environment -> local token file -> ephemeral CSPRNG.

    Never uses a hardcoded literal fallback secret.
    """
    # TODO(security): Integrate Cloud Run IAM / OAuth 2.0 OIDC verification for production multi-tenant deployments.
    # TODO(security): Provision MCP_API_TOKEN exclusively via Google Cloud Secret Manager in production.
    global _EPHEMERAL_MCP_TOKEN

    env_token = os.getenv("MCP_API_TOKEN", "").strip()
    if env_token:
        return env_token

    token_file = Path("./mcp_token.txt")
    if token_file.is_file():
        file_token = token_file.read_text(encoding="utf-8").strip()
        if file_token:
            return file_token

    if _EPHEMERAL_MCP_TOKEN is None:
        logging.warning("Generating ephemeral MCP API token. Instance-isolated!")
        _EPHEMERAL_MCP_TOKEN = secrets.token_hex(32)
    return _EPHEMERAL_MCP_TOKEN
