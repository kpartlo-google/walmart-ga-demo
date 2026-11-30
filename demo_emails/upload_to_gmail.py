#!/usr/bin/env python3
"""Insert-only Gmail demo email seeder for Walmart Store #2154 (.eml -> INBOX).

Supports three insert-only modes (NEVER sends outbound email via SMTP):
  - --mode imap   : IMAP4_SSL APPEND to imap.gmail.com:993 using an App Password
  - --mode token  : Gmail REST API users.messages.insert (gmail.insert scope)
  - --mode oauth  : Localhost 127.0.0.1 OAuth 2.0 PKCE/CSRF flow + messages.insert
"""

from __future__ import annotations

import argparse
import base64
import email
import email.policy
import email.utils
import getpass
import hashlib
import http.server
import imaplib
import json
import os
import secrets
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

GMAIL_INSERT_URL = (
    "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    "?internalDateSource=dateHeader"
)
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.insert"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
MAX_EML_BYTES = 2 * 1024 * 1024


def build_ssl_context() -> ssl.SSLContext:
    """Create a TLS 1.2+ SSLContext using certifi or macOS /etc/ssl/cert.pem."""
    cafile: str | None = None
    try:
        import certifi  # type: ignore

        candidate = certifi.where()
        if candidate and os.path.exists(candidate):
            cafile = candidate
    except ImportError:
        pass
    if cafile is None and os.path.exists("/etc/ssl/cert.pem"):
        cafile = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context(cafile=cafile)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def read_secret_from_clipboard_or_prompt(prompt_label: str, from_clipboard: bool) -> str:
    """Read token safely from /usr/bin/pbpaste or interactive hidden prompt."""
    if from_clipboard:
        pbpaste = Path("/usr/bin/pbpaste")
        if not pbpaste.exists():
            raise RuntimeError("/usr/bin/pbpaste is only available on macOS.")
        proc = subprocess.run(
            [str(pbpaste)],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        secret_val = proc.stdout.strip()
    else:
        secret_val = getpass.getpass(f"{prompt_label}: ").strip()
    if not secret_val:
        raise ValueError(f"{prompt_label} cannot be empty.")
    return secret_val


def discover_eml_files(eml_dir: Path) -> list[Path]:
    """Return sorted .eml files strictly bounded inside eml_dir."""
    base_dir = eml_dir.resolve()
    if not base_dir.is_dir():
        raise FileNotFoundError(f"Email directory not found: {base_dir}")
    files: list[Path] = []
    for entry in sorted(base_dir.glob("*.eml")):
        resolved = entry.resolve()
        if not resolved.is_relative_to(base_dir) or not resolved.is_file():
            continue
        if resolved.stat().st_size > MAX_EML_BYTES:
            raise ValueError(f"Refusing oversized .eml file: {resolved.name}")
        files.append(resolved)
    if not files:
        raise FileNotFoundError(f"No .eml files found in {base_dir}")
    return files


def parse_eml_summary(eml_path: Path) -> tuple[bytes, dict[str, str], datetime]:
    """Parse RFC-5322 headers and return (raw_bytes, metadata, parsed_datetime)."""
    raw_bytes = eml_path.read_bytes()
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    raw_date = str(msg.get("Date", "")).strip()
    dt = email.utils.parsedate_to_datetime(raw_date) if raw_date else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    meta = {
        "file": eml_path.name,
        "from": str(msg.get("From", "")),
        "to": str(msg.get("To", "")),
        "subject": str(msg.get("Subject", "")),
        "date": raw_date,
    }
    return raw_bytes, meta, dt


def run_localhost_oauth(client_secrets_path: Path, ctx: ssl.SSLContext) -> str:
    """Run OAuth 2.0 Authorization Code + PKCE flow bound strictly to 127.0.0.1."""
    resolved_secrets = client_secrets_path.resolve()
    if not resolved_secrets.is_file():
        raise FileNotFoundError(f"OAuth client JSON not found: {resolved_secrets}")
    raw_cfg = json.loads(resolved_secrets.read_text(encoding="utf-8"))
    cfg = raw_cfg.get("installed") or raw_cfg.get("web")
    if not cfg or "client_id" not in cfg:
        raise ValueError("Invalid Google OAuth client secrets JSON structure.")

    state_expected = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(48)
    code_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    captured: dict[str, str] = {}

    class _CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            got_state = params.get("state", [""])[0]
            if not secrets.compare_digest(got_state, state_expected):
                self._respond(400, b"Invalid OAuth state parameter.")
                return
            if "error" in params:
                captured["error"] = params["error"][0]
                self._respond(400, b"OAuth authorization declined.")
                return
            captured["code"] = params.get("code", [""])[0]
            self._respond(200, b"Gmail insert authorization complete. You may close this tab.")

        def _respond(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), _CallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    auth_query = urllib.parse.urlencode(
        {
            "client_id": cfg["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": GMAIL_SCOPE,
            "state": state_expected,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
        }
    )
    auth_url = f"{GOOGLE_AUTH_URL}?{auth_query}"
    print(f"Opening browser for Gmail insert authorization on 127.0.0.1:{port}...")
    webbrowser.open(auth_url)
    try:
        server.handle_request()
    finally:
        server.server_close()

    if "error" in captured or not captured.get("code"):
        raise RuntimeError("OAuth callback did not return a valid authorization code.")

    token_payload = {
        "client_id": cfg["client_id"],
        "code": captured["code"],
        "code_verifier": code_verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }
    if cfg.get("client_secret"):
        token_payload["client_secret"] = cfg["client_secret"]

    req = urllib.request.Request(
        GOOGLE_TOKEN_URL,
        data=urllib.parse.urlencode(token_payload).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, context=ctx, timeout=20) as resp:
        token_resp = json.loads(resp.read().decode("utf-8"))
    access_token = str(token_resp.get("access_token", "")).strip()
    if not access_token:
        raise RuntimeError("OAuth token response did not include an access_token.")
    return access_token


def insert_via_gmail_api(
    files: list[Path], access_token: str, mark_read: bool, ctx: ssl.SSLContext
) -> None:
    """Insert RFC-5322 messages directly into INBOX using Gmail API messages.insert."""
    labels = ["INBOX"] if mark_read else ["INBOX", "UNREAD"]
    for eml_path in files:
        raw_bytes, meta, _ = parse_eml_summary(eml_path)
        encoded = base64.urlsafe_b64encode(raw_bytes).decode("ascii")
        payload = json.dumps({"raw": encoded, "labelIds": labels}).encode("utf-8")
        req = urllib.request.Request(
            GMAIL_INSERT_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=25) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                msg_id = result.get("id", "unknown")
                print(f"[OK] Inserted {meta['file']} -> Gmail ID {msg_id} ({meta['subject']})")
        except urllib.error.HTTPError as exc:
            print(
                f"[ERROR] Gmail API HTTP {exc.code} while inserting {meta['file']}.",
                file=sys.stderr,
            )
            raise SystemExit(1) from exc


def insert_via_imap(
    files: list[Path],
    email_addr: str,
    app_password: str,
    imap_host: str,
    mark_read: bool,
    ctx: ssl.SSLContext,
) -> None:
    """APPEND RFC-5322 messages into INBOX over TLS 1.2+ IMAP4_SSL."""
    flags = "(\\Seen)" if mark_read else ""
    with imaplib.IMAP4_SSL(imap_host, 993, ssl_context=ctx) as client:
        client.login(email_addr, app_password)
        for eml_path in files:
            raw_bytes, meta, dt = parse_eml_summary(eml_path)
            internal_dt = imaplib.Time2Internaldate(dt.timestamp())
            status, _ = client.append("INBOX", flags, internal_dt, raw_bytes)
            if status != "OK":
                raise RuntimeError(f"IMAP APPEND failed for {meta['file']}: {status}")
            print(f"[OK] IMAP APPEND {meta['file']} -> INBOX ({meta['subject']})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Insert Walmart Store #2154 demo .eml memos into Gmail INBOX (no SMTP)."
    )
    parser.add_argument("--mode", choices=("token", "imap", "oauth"), default="token",
                        help="Insertion transport: Gmail API token, IMAP APPEND, or localhost OAuth.")
    parser.add_argument("--dir", type=Path, default=Path(__file__).resolve().parent,
                        help="Directory containing .eml files (default: demo_emails/).")
    parser.add_argument("--email", help="Gmail address (required for --mode imap).")
    parser.add_argument("--imap-host", default="imap.gmail.com", help="IMAP SSL host.")
    parser.add_argument("--client-secrets", type=Path,
                        help="Path to Google OAuth client_secrets.json (required for --mode oauth).")
    parser.add_argument("--from-clipboard", action="store_true",
                        help="Read Bearer token or App Password from macOS clipboard (/usr/bin/pbpaste).")
    parser.add_argument("--mark-read", action="store_true",
                        help="Insert messages as read instead of unread.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Validate and preview .eml headers and TLS setup without network calls.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    ctx = build_ssl_context()
    files = discover_eml_files(args.dir)

    if args.dry_run:
        state_label = "READ" if args.mark_read else "UNREAD"
        print(f"[DRY-RUN] Verified TLS 1.2+ context and {len(files)} .eml memos ({state_label}):")
        for eml_path in files:
            _, meta, dt = parse_eml_summary(eml_path)
            print(
                f"  - {meta['file']} | {dt.isoformat()} | From: {meta['from']} | "
                f"Subject: {meta['subject']}"
            )
        return 0

    if args.mode == "token":
        token = os.environ.get("GMAIL_ACCESS_TOKEN", "").strip()
        if not token:
            token = read_secret_from_clipboard_or_prompt(
                "Gmail OAuth Access Token (gmail.insert)", args.from_clipboard
            )
        insert_via_gmail_api(files, token, args.mark_read, ctx)
    elif args.mode == "oauth":
        if not args.client_secrets:
            raise SystemExit("--client-secrets PATH is required when --mode oauth is selected.")
        token = run_localhost_oauth(args.client_secrets, ctx)
        insert_via_gmail_api(files, token, args.mark_read, ctx)
    elif args.mode == "imap":
        email_addr = (args.email or os.environ.get("GMAIL_ADDRESS", "")).strip()
        if not email_addr:
            raise SystemExit("--email ADDRESS (or GMAIL_ADDRESS) is required for --mode imap.")
        app_pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
        if not app_pw:
            app_pw = read_secret_from_clipboard_or_prompt(
                "Gmail 16-character App Password", args.from_clipboard
            )
        insert_via_imap(files, email_addr, app_pw, args.imap_host, args.mark_read, ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
