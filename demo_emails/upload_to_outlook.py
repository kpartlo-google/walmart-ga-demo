#!/usr/bin/env python3
"""Insert-only Microsoft Outlook / M365 demo email seeder for Walmart Store #2154.

Supports two insert-only modes (NEVER sends outbound email via SMTP):
  - --mode token : Microsoft Graph POST /v1.0/me/mailFolders/inbox/messages with
                   isDraft=False + MAPI extended properties (0x0E07, 0x0039, 0x0E06)
  - --mode imap  : IMAP4_SSL APPEND to outlook.office365.com:993

Includes --from-clipboard (/usr/bin/pbpaste) and a raw tty character reader so
macOS MAX_CANON (1024 bytes) never truncates ~2,000-byte Microsoft Graph JWTs.
"""

from __future__ import annotations

import argparse
import email
import email.policy
import email.utils
import imaplib
import json
import os
import re
import ssl
import subprocess
import sys
import termios
import tty
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GRAPH_INBOX_MESSAGES_URL = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages"
GRAPH_USER_INBOX_TEMPLATE = "https://graph.microsoft.com/v1.0/users/{user}/mailFolders/inbox/messages"
_SAFE_UPN_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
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


def read_long_secret_raw_tty(prompt_label: str) -> str:
    """Read arbitrarily long JWTs bypassing macOS termios MAX_CANON=1024 truncation."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().strip()
    sys.stderr.write(f"{prompt_label} (hidden, press Enter when done): ")
    sys.stderr.flush()
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    chars: list[str] = []
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ("\r", "\n", "\x04", ""):
                break
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch in ("\x7f", "\b"):
                if chars:
                    chars.pop()
                continue
            chars.append(ch)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        sys.stderr.write("\n")
        sys.stderr.flush()
    return "".join(chars).strip()


def read_secret(prompt_label: str, from_clipboard: bool) -> str:
    """Read token/password from /usr/bin/pbpaste or raw tty reader."""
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
        secret_val = read_long_secret_raw_tty(prompt_label)
    if secret_val.lower().startswith("bearer "):
        secret_val = secret_val[7:].strip()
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


def _format_recipients(header_value: str) -> list[dict[str, dict[str, str]]]:
    recipients: list[dict[str, dict[str, str]]] = []
    for disp_name, addr in email.utils.getaddresses([header_value]):
        if addr:
            recipients.append(
                {"emailAddress": {"name": disp_name or addr, "address": addr}}
            )
    return recipients


def build_graph_message_payload(eml_path: Path, mark_read: bool) -> tuple[dict[str, Any], bytes, datetime]:
    """Convert an .eml file into a non-draft Microsoft Graph message payload."""
    raw_bytes = eml_path.read_bytes()
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)

    raw_date = str(msg.get("Date", "")).strip()
    dt = email.utils.parsedate_to_datetime(raw_date) if raw_date else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    iso_utc = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    from_name, from_addr = email.utils.parseaddr(str(msg.get("From", "")))
    body_part = msg.get_body(preferencelist=("plain",))
    body_text = body_part.get_content() if body_part else msg.get_content()

    # MAPI PR_MESSAGE_FLAGS (0x0E07): "4" = delivered unread, "1" = delivered read
    msg_flags = "1" if mark_read else "4"
    payload: dict[str, Any] = {
        "subject": str(msg.get("Subject", "")),
        "isDraft": False,
        "isRead": bool(mark_read),
        "body": {
            "contentType": "Text",
            "content": str(body_text),
        },
        "from": {
            "emailAddress": {"name": from_name or from_addr, "address": from_addr}
        },
        "sender": {
            "emailAddress": {"name": from_name or from_addr, "address": from_addr}
        },
        "toRecipients": _format_recipients(str(msg.get("To", ""))),
        "ccRecipients": _format_recipients(str(msg.get("Cc", ""))),
        "singleValueExtendedProperties": [
            {"id": "Integer 0x0E07", "value": msg_flags},
            {"id": "SystemTime 0x0039", "value": iso_utc},
            {"id": "SystemTime 0x0E06", "value": iso_utc},
        ],
    }
    msg_id = str(msg.get("Message-ID", "")).strip()
    if msg_id:
        payload["internetMessageId"] = msg_id
    return payload, raw_bytes, dt


def resolve_graph_endpoint(target_user: str | None) -> tuple[str, str]:
    """Build a validated Microsoft Graph inbox endpoint for /me or /users/{upn}."""
    cleaned = (target_user or "").strip()
    if not cleaned:
        return GRAPH_INBOX_MESSAGES_URL, "Outlook Inbox (/me)"
    if not _SAFE_UPN_RE.match(cleaned):
        raise ValueError("target_user must be a valid email/UPN address (e.g. user@domain.com).")
    encoded = urllib.parse.quote(cleaned, safe="")
    return GRAPH_USER_INBOX_TEMPLATE.format(user=encoded), f"Outlook Inbox ({cleaned})"


def insert_via_graph(
    files: list[Path],
    access_token: str,
    mark_read: bool,
    ctx: ssl.SSLContext,
    target_user: str | None = None,
) -> None:
    """POST each message to Microsoft Graph /me or /users/{target_user}/mailFolders/inbox/messages."""
    endpoint, dest_label = resolve_graph_endpoint(target_user)
    for eml_path in files:
        payload, _, _ = build_graph_message_payload(eml_path, mark_read)
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=25) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                graph_id = str(result.get("id", "unknown"))[:24]
                print(
                    f"[OK] Inserted {eml_path.name} -> {dest_label} ({graph_id}... | "
                    f"{payload['subject']})"
                )
        except urllib.error.HTTPError as exc:
            err_detail = ""
            try:
                err_json = json.loads(exc.read().decode("utf-8", errors="replace"))
                err_obj = err_json.get("error", {}) if isinstance(err_json, dict) else {}
                code = err_obj.get("code", "")
                msg = err_obj.get("message", "")
                if code or msg:
                    err_detail = f" ({code}: {msg})"
            except Exception:
                pass
            print(
                f"[ERROR] Microsoft Graph HTTP {exc.code} while inserting {eml_path.name}{err_detail}.",
                file=sys.stderr,
            )
            raise SystemExit(1) from exc


def insert_via_imap(
    files: list[Path],
    email_addr: str,
    password: str,
    imap_host: str,
    mark_read: bool,
    ctx: ssl.SSLContext,
) -> None:
    """APPEND RFC-5322 messages into Outlook INBOX via IMAP4_SSL."""
    flags = "(\\Seen)" if mark_read else ""
    with imaplib.IMAP4_SSL(imap_host, 993, ssl_context=ctx) as client:
        client.login(email_addr, password)
        for eml_path in files:
            payload, raw_bytes, dt = build_graph_message_payload(eml_path, mark_read)
            internal_dt = imaplib.Time2Internaldate(dt.timestamp())
            status, _ = client.append("INBOX", flags, internal_dt, raw_bytes)
            if status != "OK":
                raise RuntimeError(f"IMAP APPEND failed for {eml_path.name}: {status}")
            print(f"[OK] IMAP APPEND {eml_path.name} -> INBOX ({payload['subject']})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Insert Walmart Store #2154 demo .eml memos into Outlook/M365 INBOX (no SMTP)."
    )
    parser.add_argument(
        "--mode",
        choices=("token", "imap"),
        default="token",
        help="Insertion transport: Microsoft Graph token (default) or IMAP APPEND.",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Directory containing .eml files (default: demo_emails/).",
    )
    parser.add_argument("--email", help="Mailbox address (required for --mode imap).")
    parser.add_argument(
        "--target-user",
        help="Optional target mailbox email/UPN for --mode token (uses /v1.0/users/{target_user}/mailFolders/inbox/messages; requires Mail.ReadWrite.Shared + Full Access or App Mail.ReadWrite).",
    )
    parser.add_argument(
        "--imap-host",
        default="outlook.office365.com",
        help="IMAP SSL hostname (default: outlook.office365.com).",
    )
    parser.add_argument(
        "--from-clipboard",
        action="store_true",
        help="Read Graph JWT or password directly from /usr/bin/pbpaste.",
    )
    parser.add_argument(
        "--mark-read",
        action="store_true",
        help="Insert messages as read (0x0E07=1) instead of unread (0x0E07=4).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate .eml payloads, MAPI flags, and TLS 1.2+ setup without network calls.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    ctx = build_ssl_context()
    files = discover_eml_files(args.dir)

    if args.dry_run:
        endpoint, dest_label = resolve_graph_endpoint(args.target_user)
        flag_val = "1 (READ)" if args.mark_read else "4 (UNREAD)"
        print(
            f"[DRY-RUN] Verified TLS 1.2+ context and {len(files)} Graph payloads "
            f"for {dest_label} ({endpoint} | isDraft=False, Integer 0x0E07={flag_val}):"
        )
        for eml_path in files:
            payload, _, dt = build_graph_message_payload(eml_path, args.mark_read)
            sender = payload["from"]["emailAddress"]["address"]
            print(
                f"  - {eml_path.name} | {dt.isoformat()} | From: {sender} | "
                f"Subject: {payload['subject']}"
            )
        return 0

    if args.mode == "token":
        token = os.environ.get("GRAPH_ACCESS_TOKEN", "").strip()
        if not token:
            scope_hint = "Mail.ReadWrite.Shared" if args.target_user else "Mail.ReadWrite"
            token = read_secret(f"Microsoft Graph Token ({scope_hint})", args.from_clipboard)
        insert_via_graph(files, token, args.mark_read, ctx, target_user=args.target_user)
    elif args.mode == "imap":
        email_addr = (args.email or os.environ.get("OUTLOOK_ADDRESS", "")).strip()
        if not email_addr:
            raise SystemExit("--email ADDRESS (or OUTLOOK_ADDRESS) is required for --mode imap.")
        password = os.environ.get("OUTLOOK_PASSWORD", "").strip()
        if not password:
            password = read_secret("Outlook IMAP Password", args.from_clipboard)
        insert_via_imap(files, email_addr, password, args.imap_host, args.mark_read, ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
