#!/usr/bin/env python3
"""Create a formatted Google Doc containing the Walmart Store #2154 Demo Script & Prompts.

Uses Google Drive v3 multipart upload (converting rich HTML -> native Google Doc
`application/vnd.google-apps.document`) authenticated via:
  1. `GOOGLE_DOCS_ACCESS_TOKEN` env var (or `--from-clipboard`), OR
  2. `gcloud auth print-access-token` after running `gcloud auth login --enable-gdrive-access --force`.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

DOC_TITLE = "Walmart Store #2154 — Gemini Enterprise Demo Script & Live Prompts"

DOC_HTML = """<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>Walmart Store #2154 — Gemini Enterprise Demo Script &amp; Live Prompts</title>
</head>
<body style="font-family: Arial, sans-serif; color: #0F172A; line-height: 1.5;">
  <h1 style="color: #004F9A; margin-bottom: 4px;">Walmart Supercenter #2154 — Gemini Enterprise Demo Script &amp; Prompts</h1>
  <p style="color: #475569; margin-top: 0;"><strong>Persona:</strong> Rachel Lin, Store Manager (Rogers / Bentonville Supercenter #2154, Market 12) &nbsp;|&nbsp; <strong>Lifecycle:</strong> Start Your Day &rarr; Manage Your Day (Automotive Dept 10) &rarr; End Your Day &amp; Shift Handoffs</p>
  <hr>

  <h2 style="color: #0071CE;">0. Quick Pre-Demo Checklist (3 Minutes Before Presenting)</h2>
  <ul>
    <li><strong>Cloud Run MCP Connector (<code>walmart-store-ops-mcp</code>):</strong> <code>https://walmart-store-ops-mcp-363771564961.us-central1.run.app/sse</code></li>
    <li><strong>Connected Inbox &amp; Collaboration:</strong> Microsoft Outlook seeded with the 6 Store #2154 <code>.eml</code> memos (<code>./demo_emails/upload_to_outlook.py --mode token --from-clipboard</code>).</li>
    <li><strong>Gemini Enterprise Workspace:</strong> Prescriptive Memories (<code>walmart_store_manager_memories.md</code>) + Both Skills uploaded (<code>walmart-store-manager-brief</code> and <code>walmart-brand-design</code>).</li>
    <li><strong>Tab 1 Pre-Run:</strong> Run the <em>Pre-Demo 5:30 AM Morning Walk Prompt</em> below in Tab 1 five minutes ahead of time so the interactive Walmart HTML Morning Brief is ready to show immediately, then open a fresh Tab 2 for live prompts.</li>
  </ul>

  <h2 style="color: #0071CE;">1. Opening Talk Track (0:00 &ndash; 0:45)</h2>
  <p><em>&ldquo;Every morning at a Walmart Supercenter, a Store Manager has less than 30 minutes before the 6:00 AM Coach huddle to piece together overnight shift handoff notes, department sales and margin data in BigQuery, open associate tasks inside MyWalmart, dock trailer manifests, Coach emails in Outlook, and One Walmart policies. Today we&rsquo;ll walk through Store Manager Rachel Lin&rsquo;s day at Store #2154&mdash;how Gemini Enterprise helps her Start Her Day, Manage a live Automotive crisis during Her Day, and End Her Day with clean shift-to-shift handoff accountability.&rdquo;</em></p>

  <h2 style="color: #0071CE;">2. Pre-Run Prompt (Keep Open in Tab 1 — Simulated 5:30 AM Morning Brief)</h2>
  <p><strong>Presenter Note:</strong> Run this ahead of the meeting in Tab 1 (uses only the 7 read-only MCP tools + Outlook search, zero confirmation popups) to showcase what an autonomous morning run prepares before Rachel walks the floor:</p>
  <pre style="background-color: #F1F5F9; padding: 12px; border-left: 4px solid #0071CE; font-family: Consolas, monospace; white-space: pre-wrap;">Give me my 5:30 AM Start Your Day morning walk briefing for Store 2154 before our 6:00 AM Coach huddle. Show me how our departments are performing against plan, what Overnight handed off, any overdue or critical MyWalmart tasks, where staffing, inbound trucks, OPD, or Auto Care Center operations need attention today, what came into my inbox overnight, and the top three One Walmart policy-backed actions I need to drive first.</pre>
  <ul>
    <li><strong>What Gemini Synthesizes:</strong> Pulls raw BigQuery metrics across all 10 departments, Overnight Coach Logan Pierce&rsquo;s handoff note, MyWalmart task backlog, associate schedules, inbound trailers, One Walmart SOPs, and Outlook emails (2:00 PM Market 12 Director walk, Bay 4 lockout, battery core alert) into a single-file <strong>Walmart-branded interactive HTML Morning Walk Workbench</strong>.</li>
  </ul>

  <h2 style="color: #0071CE;">3. Live Prompt 1 — Start Your Day: Shift Handoff, Inbox &amp; MyWalmart Backlog</h2>
  <p><strong>Talk Track:</strong> <em>&ldquo;Let&rsquo;s start live as Rachel walks into Store #2154. Instead of checking four separate apps, she asks Gemini to catch her up across last night&rsquo;s shift handoff notes, her Outlook inbox, and completed vs. open MyWalmart associate tasks.&rdquo;</em></p>
  <pre style="background-color: #F1F5F9; padding: 12px; border-left: 4px solid #FFC220; font-family: Consolas, monospace; white-space: pre-wrap;">I just walked into Store 2154—catch me up on last night's shift handoff notes and any urgent emails from my Coaches or Market leadership, and compare our completed MyWalmart tasks from overnight against the open backlog my morning team inherited.</pre>
  <ul>
    <li><strong>What It Demonstrates:</strong> Shift-to-shift continuity (Grocery HVDC finished 100%, GM RDC Door 3 paused at 60% after pallet-jack battery fault), <strong>MyWalmart</strong> <code>HISTORICAL</code> completed tasks vs. <code>OPEN_BACKLOG</code> (<code>OVERDUE</code> &amp; <code>CRITICAL</code> tasks), and Outlook synthesis flagging Market Director Grant Holloway&rsquo;s 2:00 PM walk.</li>
  </ul>

  <h2 style="color: #0071CE;">4. Live Prompt 2 — Manage Your Day: Automotive (Dept 10) Deep Dive + Teams Dispatch</h2>
  <p><strong>Talk Track:</strong> <em>&ldquo;Morning metrics and handoff notes both flagged Department 10—our Auto Care Center—in Action Required status with wait times spiking ahead of winter tire appointments. Watch how Gemini combines SKU inventory, live inbound truck manifests, associate certifications, and One Walmart SOPs, then dispatches the recovery plan over Microsoft Teams.&rdquo;</em></p>
  <pre style="background-color: #F1F5F9; padding: 12px; border-left: 4px solid #0071CE; font-family: Consolas, monospace; white-space: pre-wrap;">Drill into our Automotive department—why are bay wait times spiking, do we have the 265/70R17 tires and certified technicians to cover today's appointments, what does One Walmart policy allow us to do right now for staffing, tire substitutions, and that battery core warning, and send a Teams message to Marcus Vance and Receiving so they execute the recovery plan immediately.</pre>
  <ul>
    <li><strong>SKU + Inbound Truck Manifest:</strong> Finds <code>SKU-551048291</code> (<em>Goodyear Wrangler Workhorse AT 265/70R17</em>) has only <code>8</code> units on the rack vs. <code>24</code> reserved for today&rsquo;s 6 pre-paid 4-tire installs (<code>-16</code> shortfall), locates <strong><code>36</code> units sitting sealed at Dock Door 6 on Tire DC Trailer <code>TRK-TDC-8841</code></strong> (citing <strong><code>OW-SOP-LOG-115</code></strong> 60-min priority unload), and verifies in-stock <em>Bridgestone Dueler AT</em> (<code>SKU-551048805</code>, <code>+12.6%</code> retail delta) qualifies under <strong><code>OW-SOP-ACC-312</code> (<code>&lt;= 15%</code> customer price-match override)</strong> for immediate 7:00 AM bay installs.</li>
    <li><strong>Schedule + One Walmart Safety Rules:</strong> Identifies 5:15 AM sick call-out from ACC Tech <code>Jordan Ellis</code>, verifies <strong><code>OW-SOP-ACC-104</code> &amp; <code>OW-POL-PPL-219</code></strong> require an active <code>TIA_CERTIFIED_TECH</code> for lift operation and dual-tech lug-torque verification, pulls cross-trained <strong><code>Derek Holloway</code></strong> from Sporting Goods (<code>DEPT-09</code>, active <code>TIA_CERTIFIED_TECH</code>, zero overtime risk) into the bays while assigning <strong><code>Hannah Kim</code></strong> (<code>ACC_SERVICE_WRITER</code>) to counter check-ins, and prioritizes wrapping <code>51</code> spent battery cores (<code>MW-TSK-9014</code>, 3 over <strong><code>OW-POL-ACC-208</code>&rsquo;s 48-unit EPA cap</strong>) at Door 7 for 10:30 AM Reverse Logistics trailer <code>TRK-HAZ-1055</code>.</li>
    <li><strong>Teams Action Tool:</strong> Executes <code>send_teams_chat</code> to align Coach Marcus Vance and Receiving TL Elena Rostova.</li>
  </ul>

  <h2 style="color: #0071CE;">5. Live Prompt 3 — Manage Your Day Follow-Up: Vendor Escalation Email Draft</h2>
  <p><strong>Talk Track:</strong> <em>&ldquo;Bay 4&rsquo;s hydraulic lift is also locked out, and the vendor quoted Tuesday afternoon. Let&rsquo;s have Gemini pull the exact ticket and vendor contact from Outlook and draft an urgent escalation email before the 2:00 PM Market Walk.&rdquo;</em></p>
  <pre style="background-color: #F1F5F9; padding: 12px; border-left: 4px solid #FFC220; font-family: Consolas, monospace; white-space: pre-wrap;">Draft an urgent escalation email to Ozark Lift dispatch and Market 12 Facilities, copying Marcus Vance, to get Bay 4's hydraulic lift repaired this morning before our 2:00 PM Market Walk.</pre>
  <ul>
    <li><strong>What It Demonstrates:</strong> Extracts <strong>Brad Keller</strong> (<code>brad.keller@ozarklift-demo.internal</code>), <code>facilities.market12@walmart-demo.internal</code>, and ticket <strong><code>#HYD-44892</code></strong> from Tyler Garrett&rsquo;s Outlook incident email, pairs it with the <code>118-min</code> bay wait metric and <strong><code>OW-SOP-ACC-104</code></strong> P1 escalation threshold, and produces a clean copy-ready email draft.</li>
  </ul>

  <h2 style="color: #0071CE;">6. Live Prompt 4 — End Your Day: Closing Wrap-Up &amp; Overnight Shift Handoff Log</h2>
  <p><strong>Talk Track:</strong> <em>&ldquo;Finally, at the end of Rachel&rsquo;s shift, she reconciles remaining MyWalmart tasks and logs a structured shift handoff note back into the system so Overnight Coach Logan Pierce has zero blind spots tonight.&rdquo;</em></p>
  <pre style="background-color: #F1F5F9; padding: 12px; border-left: 4px solid #0071CE; font-family: Consolas, monospace; white-space: pre-wrap;">Help me close out my day at Store 2154—reconcile our open and overdue MyWalmart tasks across departments, check which inbound trailers still need dock attention, and log a high-priority closing shift handoff note from Rachel Lin to Overnight Coach Logan Pierce with every unresolved task ID and priority his crew needs to own tonight.</pre>
  <ul>
    <li><strong>What It Demonstrates:</strong> Applies <strong><code>OW-POL-OPS-401</code></strong> (attaching every unresolved <code>CRITICAL</code>/<code>HIGH</code> MyWalmart task ID) and writes a structured <code>CLOSING &rarr; OVERNIGHT</code> handoff record via <code>log_shift_handoff_note</code>.</li>
  </ul>
</body>
</html>
"""


def get_ssl_context() -> ssl.SSLContext:
    cafile: str | None = None
    try:
        import certifi  # type: ignore[import-not-found]

        cafile = certifi.where()
    except ImportError:
        if os.path.exists("/etc/ssl/cert.pem"):
            cafile = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context(cafile=cafile)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def resolve_access_token(account: str | None, from_clipboard: bool) -> str:
    env_tok = os.environ.get("GOOGLE_DOCS_ACCESS_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if from_clipboard:
        tok = subprocess.check_output(["/usr/bin/pbpaste"], text=True).strip()
        if not tok:
            raise RuntimeError("Clipboard is empty.")
        return tok
    cmd = ["gcloud", "auth", "print-access-token", "--quiet"]
    if account:
        cmd.insert(3, account)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(
            "Unable to obtain token from gcloud. Run: gcloud auth login --enable-gdrive-access --force"
        )
    return proc.stdout.strip()


def upload_google_doc(title: str, html_body: str, token: str, quota_project: str | None) -> dict[str, str]:
    boundary = f"wmt_doc_{uuid.uuid4().hex}"
    metadata = {
        "name": title,
        "mimeType": "application/vnd.google-apps.document",
    }
    parts = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\n"
        "Content-Type: text/html; charset=UTF-8\r\n\r\n"
        f"{html_body}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")

    url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,webViewLink"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": f"multipart/related; boundary={boundary}",
    }
    if quota_project:
        headers["X-Goog-User-Project"] = quota_project

    req = urllib.request.Request(url, data=parts, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=25, context=get_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the Walmart Store #2154 Demo Script Google Doc.")
    parser.add_argument("--title", default=DOC_TITLE, help="Title of the created Google Doc.")
    parser.add_argument("--account", help="Optional gcloud account email (e.g. admin@kpartlo.altostrat.com).")
    parser.add_argument("--quota-project", default="", help="Optional GCP project for X-Goog-User-Project header.")
    parser.add_argument("--from-clipboard", action="store_true", help="Read OAuth token with drive.file scope from clipboard.")
    parser.add_argument("--dry-run", action="store_true", help="Validate HTML payload without calling Google Drive API.")
    args = parser.parse_args()

    if args.dry_run:
        print(f"[DRY-RUN] Ready to create Google Doc '{args.title}' ({len(DOC_HTML)} bytes HTML).")
        return 0

    token = resolve_access_token(args.account, args.from_clipboard)
    try:
        created = upload_google_doc(args.title, DOC_HTML, token, args.quota_project.strip() or None)
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        if exc.code == 403 and "insufficientPermissions" in err_text:
            print(
                "ERROR: Current gcloud token lacks Google Drive scope.\n"
                "Run:\n  gcloud auth login --enable-gdrive-access --force\n"
                "Then re-run this script.",
                file=sys.stderr,
            )
            return 2
        raise RuntimeError(f"Drive API HTTP {exc.code}: {err_text}") from exc

    print(f"Created Google Doc : {created.get('name')}")
    print(f"Document ID        : {created.get('id')}")
    print(f"Open in Browser    : {created.get('webViewLink')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
