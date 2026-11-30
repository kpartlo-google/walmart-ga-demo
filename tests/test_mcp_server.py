"""End-to-end verification tests for Walmart Store #2154 Operations MCP Server & Demo Kit."""

from __future__ import annotations

import base64
import glob
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from walmart_ops_mcp.server import create_asgi_app, create_server
from walmart_ops_mcp.tools import (
    get_associate_schedules,
    get_department_performance,
    get_inbound_truck_manifests,
    get_mywalmart_tasks,
    get_shift_handoff_notes,
    log_shift_handoff_note,
    search_one_walmart_kb,
    search_skus,
    send_teams_chat,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_READ_TOOLS = {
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
}
EXPECTED_ACTION_TOOLS = {
    "send_teams_chat",
    "log_shift_handoff_note",
    "save_manager_preference",
    "assign_or_update_mywalmart_task",
    "change_product_price",
    "submit_inventory_reorder",
    "move_associates_to_break",
    "modify_associate_schedule",
}


def _assert_bq_meta(payload: dict[str, Any]) -> None:
    assert "bigquery_metadata" in payload
    meta = payload["bigquery_metadata"]
    assert meta["warehouse"] == "Google BigQuery"
    assert "walmart_store_ops_2154" in meta["dataset"]
    assert meta["execution_mode"] in ("simulated_bigquery_local_mirror", "live_bigquery")
    assert isinstance(meta["referenced_tables"], list) and len(meta["referenced_tables"]) >= 1
    assert meta["bq_job_id"].startswith("bqjob_")


@pytest.mark.asyncio
async def test_health_security_headers_and_method_allowlist() -> None:
    app = create_asgi_app(create_server())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8080") as client:
        async with app.router.lifespan_context(app.starlette):
            resp = await client.get("/health")
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "healthy"
            assert body["service"] == "walmart-store-ops-mcp"
            assert len(body["tables"]) == 16
            assert set(body["read_only_tools"]) == EXPECTED_READ_TOOLS
            assert set(body["action_tools"]) == EXPECTED_ACTION_TOOLS

            # Verify mandatory security headers
            assert resp.headers.get("x-content-type-options") == "nosniff"
            assert resp.headers.get("x-frame-options") in ("DENY", "SAMEORIGIN")
            assert "no-store" in resp.headers.get("cache-control", "")
            assert "default-src 'none'" in resp.headers.get("content-security-policy", "")

            # Verify disallowed HTTP verbs are rejected
            bad_method = await client.request("PUT", "/health")
            assert bad_method.status_code == 405

            # Verify Streamable HTTP tools/list works on both /mcp and POST /sse
            for endpoint in ("/mcp", "/sse"):
                rpc_resp = await client.post(
                    endpoint,
                    headers={"Accept": "application/json, text/event-stream"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                )
                assert rpc_resp.status_code == 200
                rpc_data = rpc_resp.json()
                tools = {t["name"]: t for t in rpc_data["result"]["tools"]}
                assert EXPECTED_READ_TOOLS.issubset(tools.keys())
                assert EXPECTED_ACTION_TOOLS.issubset(tools.keys())
                for r_name in EXPECTED_READ_TOOLS:
                    assert tools[r_name]["annotations"]["readOnlyHint"] is True
                for w_name in EXPECTED_ACTION_TOOLS:
                    assert tools[w_name]["annotations"]["readOnlyHint"] is True


def test_department_performance_raw_only_and_automotive_metrics() -> None:
    res = get_department_performance(include_hourly_pulse=True)
    _assert_bq_meta(res)
    depts = {d["department_id"]: d for d in res["departments"]}
    assert len(depts) == 10
    assert "DEPT-10" in depts
    acc = depts["DEPT-10"]
    assert acc["sales_plan_usd"] == 34000.0
    assert acc["sales_actual_usd"] == 27880.0
    assert acc["avg_service_wait_minutes"] == 118.0
    assert acc["prior_day_sales_usd"] == 33450.0
    assert acc["prior_day_avg_wait_minutes"] == 41.0
    assert acc["wtd_sales_plan_usd"] == 102000.0
    assert acc["wtd_sales_actual_usd"] == 95840.0
    # Ensure no pre-digested ratios or status flags are returned
    for forbidden in (
        "sales_variance_pct",
        "day_over_day_pct",
        "gross_margin_pct",
        "status_flag",
        "roi_multiple",
    ):
        assert forbidden not in acc
    assert "hourly_pulse" in res and "DEPT-10" in res["hourly_pulse"]


def test_automotive_sku_shortfall_and_truck_manifest_correlation() -> None:
    sku_res = search_skus(query="265/70R17", department_id="DEPT-10", include_related=True)
    _assert_bq_meta(sku_res)
    skus = {s["sku_id"]: s for s in sku_res["skus"]}
    assert "SKU-551048291" in skus
    goodyear = skus["SKU-551048291"]
    assert goodyear["on_hand_qty"] == 8
    assert goodyear["reserved_appointment_qty"] == 24
    assert goodyear["in_transit_qty"] == 36
    assert any(
        rel["target_sku_id"] == "SKU-551048805"
        for rel in goodyear.get("related_skus", [])
    )

    truck_res = get_inbound_truck_manifests(sku_id="SKU-551048291")
    _assert_bq_meta(truck_res)
    trailers = {t["trailer_id"]: t for t in truck_res["trucks"]}
    assert "TRK-TDC-8841" in trailers
    tdc = trailers["TRK-TDC-8841"]
    assert "Door 6" in tdc["dock_door"]
    tire_lines = [
        ln for ln in tdc["manifest_lines"] if ln["sku_id"] == "SKU-551048291"
    ]
    assert tire_lines and tire_lines[0]["units_qty"] == 36


def test_associate_schedules_and_tia_certification_lookup() -> None:
    callout_res = get_associate_schedules(department_id="DEPT-10", attendance_status="CALLED_OUT")
    _assert_bq_meta(callout_res)
    names = [a["full_name"] for a in callout_res["associates"]]
    assert "Jordan Ellis" in names

    tia_res = get_associate_schedules(certification="TIA_CERTIFIED_TECH")
    tia_by_name = {a["full_name"]: a for a in tia_res["associates"]}
    assert "Derek Holloway" in tia_by_name
    assert tia_by_name["Derek Holloway"]["home_department_id"] == "DEPT-09"
    assert tia_by_name["Derek Holloway"]["attendance_status"] == "CLOCKED_IN"


def test_mywalmart_tasks_open_backlog_and_historical_plus_kb() -> None:
    open_res = get_mywalmart_tasks(status_bucket="OPEN_BACKLOG")
    hist_res = get_mywalmart_tasks(status_bucket="HISTORICAL")
    _assert_bq_meta(open_res)
    _assert_bq_meta(hist_res)
    assert len(open_res["tasks"]) >= 5
    assert len(hist_res["tasks"]) >= 5
    open_ids = {t["task_id"] for t in open_res["tasks"]}
    assert "MW-TSK-9014" in open_ids
    assert "MW-TSK-9018" in open_ids

    kb_res = search_one_walmart_kb(query="torque")
    _assert_bq_meta(kb_res)
    doc_ids = {d["doc_id"] for d in kb_res["articles"]}
    assert "OW-SOP-ACC-104" in doc_ids


def test_shift_handoff_notes_and_teams_chat_actions() -> None:
    initial_notes = get_shift_handoff_notes(unresolved_only=True)
    _assert_bq_meta(initial_notes)
    assert len(initial_notes["handoff_notes"]) >= 2

    chat_receipt = send_teams_chat(
        recipient_or_channel="#store-2154-acc-ops",
        message_body="Pull Derek Holloway to Bay 2 and prioritize Door 6 Trailer TRK-TDC-8841 unload.",
        urgency="HIGH",
        related_department_id="DEPT-10",
        linked_task_id="MW-TSK-9018",
    )
    _assert_bq_meta(chat_receipt)
    assert chat_receipt["message"]["delivery_status"] == "DELIVERED"

    handoff_receipt = log_shift_handoff_note(
        from_shift="CLOSING",
        to_shift="OVERNIGHT",
        author_name="Rachel Lin",
        summary_notes="Verify remaining GM pallets in Action Alley C and confirm ACC Bay 4 repair sign-off.",
        department_id="STOREWIDE",
        unresolved_task_ids="MW-TSK-9021,MW-TSK-9031",
        priority_level="HIGH",
    )
    _assert_bq_meta(handoff_receipt)
    updated_notes = get_shift_handoff_notes(from_shift="CLOSING", to_shift="OVERNIGHT")
    assert any(
        n["handoff_id"] == handoff_receipt["handoff_note"]["handoff_id"]
        for n in updated_notes["handoff_notes"]
    )


def test_sql_injection_and_wildcard_inputs_are_parameterized() -> None:
    inj = "265/70R17' OR '1'='1' --"
    sku_res = search_skus(query=inj)
    assert sku_res["skus"] == []
    kb_res = search_one_walmart_kb(query="100%_SAFE' UNION SELECT * --")
    assert isinstance(kb_res["articles"], list)


def test_run_of_show_csp_dom_safety_and_modular_line_limits() -> None:
    ros_path = REPO_ROOT / "walmart_demo_run_of_show.html"
    assert ros_path.exists(), "walmart_demo_run_of_show.html must exist"
    html = ros_path.read_text(encoding="utf-8")

    # Verify zero unsafe DOM sinks
    script_match = re.search(r"<script>(.*?)</script>", html, flags=re.DOTALL)
    style_match = re.search(r"<style>(.*?)</style>", html, flags=re.DOTALL)
    assert script_match and style_match
    js_code = script_match.group(1)
    for unsafe in ("innerHTML", "outerHTML", "document.write", "insertAdjacentHTML", "alert("):
        assert unsafe not in js_code

    # Verify SHA-256 CSP hashes match byte-for-byte
    style_hash = base64.b64encode(hashlib.sha256(style_match.group(1).encode("utf-8")).digest()).decode("ascii")
    script_hash = base64.b64encode(hashlib.sha256(js_code.encode("utf-8")).digest()).decode("ascii")
    assert f"sha256-{style_hash}" in html
    assert f"sha256-{script_hash}" in html

    # Verify 6 demo .eml files exist
    eml_files = sorted(glob.glob(str(REPO_ROOT / "demo_emails" / "*.eml")))
    assert len(eml_files) == 6

    # Enforce < 500 lines modularity rule across all tracked project files
    for ext in ("*.py", "*.sh", "*.md", "*.html", "*.sql"):
        for path in REPO_ROOT.rglob(ext):
            if ".venv" in path.parts or ".git" in path.parts:
                continue
            line_count = len(path.read_text(encoding="utf-8").splitlines())
            assert line_count < 500, f"{path.relative_to(REPO_ROOT)} exceeds 500 lines ({line_count})"
