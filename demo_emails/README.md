# Walmart Store #2154 — Demo Email Seeding (`demo_emails/`)

This directory contains **6 RFC-5322 `.eml` field memos** addressed to **Rachel Lin** (`rachel.lin@walmart-demo.internal`, Store Manager — Rogers Supercenter #2154) along with **insert-only** Gmail and Microsoft Outlook seeding utilities.

> **Design Guardrail:** Every `.eml` file contains **selective qualitative field context, human root-cause notes, vendor ticket numbers, and One Walmart policy references only**—never full department sales ledgers or pre-computed variance percentages. Gemini Enterprise must combine `walmart-store-ops-mcp` telemetry + One Walmart KB rules + Inbox search to construct complete operational answers and draft executive escalations.

---

## Included Field Memos

| File | Sender & Role | Timestamp (CT) | Operational Context |
| :--- | :--- | :--- | :--- |
| `01_overnight_coach_dock_and_handoff_note.eml` | **Logan Pierce** — Overnight Coach, Store #2154 | Mon, 16 Nov 2026 05:38 | `TRK-HVDC-2190` cleared at Door 1; `TRK-RDC-4410` paused at Door 3 after pallet jack battery fault (`DOCK-PALLET-GM14` unworked); `TRK-TDC-8841` at Door 6 at 6:12 AM; ACC Tech **Jordan Ellis** out sick. |
| `02_acc_bay4_hydraulic_lift_lockout_incident.eml` | **Tyler Garrett** — ACC Team Lead (Dept 10) | Sun, 15 Nov 2026 17:14 | Bay 4 Hydraulic Lift locked out; vendor ticket **`#HYD-44892`** with **Brad Keller** at Ozark Lift (`brad.keller@ozarklift-demo.internal`) needs Store Manager escalation for Monday AM dispatch. |
| `03_acc_battery_core_hazmat_audit_warning.eml` | **Sandra Cho** — Market 12 AP & Compliance | Mon, 16 Nov 2026 05:52 | Spent battery cores exceed `OW-POL-ACC-208`; flags MyWalmart task `MW-TSK-9014`, `OW-SOP-ACC-104` lug-torque logs, and 10:00 AM Door 7 staging cutoff for `TRK-HAZ-1055` before the 2:00 PM walk. |
| `04_tire_dc_6094_expedited_winter_allocation.eml` | **Darnell Washington** — Bentonville DC #6094 | Mon, 16 Nov 2026 04:45 | Ozark freeze spike on `265/70R17` tires (`SKU-551048291`); expedited load on `TRK-TDC-8841` + `OW-SOP-ACC-312` equivalent load-index substitution rule for 7:00 AM appointments. |
| `05_opd_cold_snap_nil_pick_and_dispense_note.eml` | **Keisha Grant** — Digital / OPD Coach | Mon, 16 Nov 2026 06:08 | Early OPD nil-picks on winter de-icer (`SKU-551077412`) trapped on unworked GM receiving pallets; 6:00 AM commuter rush pushing dispense bay wait times above target. |
| `06_market_director_2pm_supercenter_walk_agenda.eml` | **Grant Holloway** — Market 12 Director | Sun, 15 Nov 2026 19:40 | Confirms **2:00 PM Monday walk** covering (1) ACC winter tire conversion, bay SLA & Hazmat, (2) OPD FTPR & dispense speed, and (3) MyWalmart critical task closure & shift handoffs. |

---

## 1. Dry-Run Validation (No Network Calls)

Verify TLS 1.2+ certificate setup (`certifi` / `/etc/ssl/cert.pem`) and inspect parsed headers before uploading:

```bash
./demo_emails/upload_to_gmail.py --dry-run
./demo_emails/upload_to_outlook.py --dry-run
```

---

## 2. Seed Gmail Inbox (Insert-Only, Zero SMTP)

Messages are inserted directly into `INBOX` as **unread** (`--mark-read` optional) preserving original `From`, `To`, `Cc`, and `Date` timestamps.

### Option A — OAuth Access Token (`gmail.insert` scope) + macOS Clipboard
1. Generate a token with scope `https://www.googleapis.com/auth/gmail.insert` (e.g., via OAuth 2.0 Playground) and copy it to your clipboard.
2. Run:
   ```bash
   ./demo_emails/upload_to_gmail.py --mode token --from-clipboard
   ```

### Option B — Localhost OAuth 2.0 Callback (`127.0.0.1` + PKCE/CSRF)
```bash
./demo_emails/upload_to_gmail.py --mode oauth --client-secrets /path/to/client_secrets.json
```

### Option C — Gmail App Password (`imap.gmail.com:993` `APPEND`)
1. Copy your 16-character Google App Password to the clipboard.
2. Run:
   ```bash
   ./demo_emails/upload_to_gmail.py --mode imap --email you@gmail.com --from-clipboard
   ```

---

## 3. Seed Microsoft Outlook / M365 Inbox (Insert-Only, Zero SMTP)

Uses Microsoft Graph `POST /v1.0/me/mailFolders/inbox/messages` with `isDraft: false` and MAPI extended properties (`Integer 0x0E07 = "4"` unread / `"1"` read, `SystemTime 0x0039`, `SystemTime 0x0E06`) so messages appear as genuine received emails rather than drafts.

### Option A — Microsoft Graph Explorer Token + `--from-clipboard` (Recommended on macOS)
1. Sign in to [Graph Explorer](https://developer.microsoft.com/en-us/graph/graph-explorer), consent to **`Mail.ReadWrite`**, and copy your **Access token** to the clipboard.
2. Run (uses `/usr/bin/pbpaste` or a raw `tty` reader so macOS `MAX_CANON = 1024` never truncates ~2,000-byte Microsoft JWTs):
   ```bash
   ./demo_emails/upload_to_outlook.py --mode token --from-clipboard
   ```

### Option B — IMAP `APPEND` (`outlook.office365.com:993`)
```bash
./demo_emails/upload_to_outlook.py --mode imap --email you@yourdomain.com --from-clipboard
```
