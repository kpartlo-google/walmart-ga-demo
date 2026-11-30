"""Verification and security tests for PRD 2001 Field Manager Daily Brief capabilities."""

from __future__ import annotations

import re

import pytest

from scripts.seed_bigquery import TABLE_SPECS, validate_seed_alignment
from walmart_ops_mcp.data.date_shift import current_store_date
from walmart_ops_mcp.tools import (
    assign_or_update_mywalmart_task,
    change_product_price,
    get_associate_schedules,
    get_calendar_and_external_signals,
    get_communications_and_amp,
    get_customer_feedback,
    get_manager_daily_brief_context,
    get_mywalmart_tasks,
    modify_associate_schedule,
    move_associates_to_break,
    save_manager_preference,
    search_skus,
    submit_inventory_reorder,
)


def _assert_bq_meta(payload: dict, expected_tables: set[str]) -> None:
    assert "bigquery_metadata" in payload
    meta = payload["bigquery_metadata"]
    assert meta["warehouse"] == "Google BigQuery"
    assert "walmart_store_ops_2154" in meta["dataset"]
    refs = " ".join(meta["referenced_tables"])
    for table in expected_tables:
        assert table in refs


def test_manager_context_profiles_and_preference_progression() -> None:
    ctx = get_manager_daily_brief_context()
    _assert_bq_meta(ctx, {"dim_manager_profiles"})
    by_id = {p["manager_id"]: p for p in ctx["manager_profiles"]}
    assert {"MGR-2154-01", "MGR-2154-02", "MGR-2154-05"}.issubset(by_id.keys())

    rachel = by_id["MGR-2154-01"]
    assert rachel["manager_name"] == "Rachel Lin"
    assert rachel["personalization_maturity"] == "ESTABLISHED"
    assert rachel["brief_snapshot_id"].startswith("SNAP-2154-")
    assert rachel["brief_generated_at"]
    assert rachel["brief_data_cutoff_at"]
    assert isinstance(rachel["learned_preferences"], list) and len(rachel["learned_preferences"]) >= 2

    marcus = by_id["MGR-2154-02"]
    assert marcus["personalization_maturity"] == "GROWING"

    asha = by_id["MGR-2154-05"]
    assert asha["manager_name"] == "Asha Reynolds"
    assert asha["personalization_maturity"] == "DEFAULT_NEW_MANAGER"

    saved = save_manager_preference(
        manager_id="MGR-2154-05",
        preference_note="Lead with closing Action Alley freight exceptions and seasonal endcap stock.",
        preference_source="explicit_conversation",
        preferred_layout_style="CONCISE_EXCEPTION_CARDS",
        preferred_detail_level="BRIEF_HIGHLIGHTS",
        priority_focus_topics="Action Alley Freight,Seasonal Endcaps",
    )
    _assert_bq_meta(saved, {"dim_manager_profiles"})
    assert saved["status"] == "saved"
    assert saved["mandatory_corporate_visibility_preserved"] is True
    updated = saved["manager_profile"]
    assert updated["personalization_maturity"] == "GROWING"
    assert updated["preferred_layout_style"] == "CONCISE_EXCEPTION_CARDS"
    assert updated["preferred_detail_level"] == "BRIEF_HIGHLIGHTS"

    refetched = get_manager_daily_brief_context(manager_id="MGR-2154-05")
    assert refetched["count"] == 1
    assert refetched["manager_profiles"][0]["personalization_maturity"] == "GROWING"
    assert any(
        "Action Alley freight" in entry["note"]
        for entry in refetched["manager_profiles"][0]["learned_preferences"]
    )


def test_communications_amp_mandatory_corporate_and_teams() -> None:
    mandatory = get_communications_and_amp(visibility_tier="MANDATORY_CORPORATE")
    _assert_bq_meta(mandatory, {"fact_amp_communications", "fact_teams_messages"})
    assert mandatory["amp_count"] >= 2
    assert all(
        item["visibility_tier"] == "MANDATORY_CORPORATE"
        for item in mandatory["amp_communications"]
    )
    assert mandatory["teams_count"] >= 3

    filtered = get_communications_and_amp(
        query="Battery",
        include_teams_messages=True,
        teams_channel="#store-2154-acc-ops",
    )
    assert any(item["amp_id"] == "AMP-2026-W47-01" for item in filtered["amp_communications"])
    assert all(
        "#store-2154-acc-ops" in msg["recipient_or_channel"].lower()
        for msg in filtered["teams_messages"]
    )

    no_teams = get_communications_and_amp(include_teams_messages=False)
    assert no_teams["teams_count"] == 0
    assert no_teams["teams_messages"] == []


def test_calendar_events_and_external_signals() -> None:
    res = get_calendar_and_external_signals(event_date=current_store_date().isoformat())
    _assert_bq_meta(res, {"fact_store_calendar_events", "fact_external_signals"})
    titles = [ev["title"] for ev in res["calendar_events"]]
    assert any("Market 12 Director" in t for t in titles)
    assert res["signal_count"] >= 5

    acc_high = get_calendar_and_external_signals(severity="HIGH", department_id="DEPT-10")
    assert any(sig["signal_id"] == "EXT-2154-WX01" for sig in acc_high["external_signals"])


def test_customer_feedback_filtering_and_pii_masking() -> None:
    all_fb = get_customer_feedback()
    _assert_bq_meta(all_fb, {"fact_customer_feedback"})
    assert all_fb["count"] >= 7

    for row in all_fb["customer_feedback"]:
        ref = row["customer_ref"]
        verb = row["customer_verbatim"]
        assert "@" not in ref and "@" not in verb
        assert not re.search(r"\b\d{3}-\d{2}-\d{4}\b", verb)

    low_rated = get_customer_feedback(max_rating=2)
    assert low_rated["count"] >= 3
    assert all(int(row["star_rating"]) <= 2 for row in low_rated["customer_feedback"])

    acc_fb = get_customer_feedback(department_id="DEPT-10", query="265/70R17")
    assert acc_fb["count"] >= 1
    opd_fb = get_customer_feedback(department_id="DEPT-OPD")
    assert opd_fb["count"] >= 1


def test_assign_and_update_mywalmart_task() -> None:
    created = assign_or_update_mywalmart_task(
        title="Stage Rain-X De-Icer pallet to Auto Aisle J3 before 8:30 AM wave",
        department_id="DEPT-OPD",
        category="DAILY_BRIEF_FOLLOWUP",
        assigned_associate_id="ASC-2118",
        assigned_associate_name="Noah Alvarez",
        assigned_role="OPD Team Lead",
        shift_window="OPENING",
        priority="HIGH",
        task_notes="Assigned directly from Squiggly Morning Brief recommendation.",
    )
    _assert_bq_meta(created, {"fact_mywalmart_tasks"})
    assert created["status"] == "created"
    new_task_id = created["task"]["task_id"]
    assert new_task_id.startswith("MW-TSK-2154-")

    updated = assign_or_update_mywalmart_task(
        task_id="MW-TSK-9019",
        assigned_associate_id="ASC-2106",
        assigned_associate_name="Derek Holloway",
        status="IN_PROGRESS",
        task_notes="Derek Holloway flexed from Dept 09 to Bay 2 for OW-SOP-ACC-104 coverage.",
    )
    assert updated["status"] == "updated"
    assert updated["task"]["status"] == "IN_PROGRESS"
    assert updated["task"]["department_id"] == "DEPT-10"
    assert updated["task"]["assigned_associate_name"] == "Derek Holloway"

    open_tasks = get_mywalmart_tasks(status_bucket="OPEN_BACKLOG")
    by_id = {t["task_id"]: t for t in open_tasks["tasks"]}
    assert new_task_id in by_id
    assert by_id["MW-TSK-9019"]["assigned_associate_name"] == "Derek Holloway"


def test_security_sqli_wildcard_and_input_validation() -> None:
    sqli = "' OR '1'='1' --"
    wildcard = "100%_TEST\\"
    for payload in (sqli, wildcard):
        assert get_manager_daily_brief_context(query=payload)["manager_profiles"] == []
        assert get_communications_and_amp(query=payload, include_teams_messages=False)["amp_communications"] == []
        assert get_calendar_and_external_signals(department_id=payload)["calendar_events"] == []
        assert get_customer_feedback(query=payload)["customer_feedback"] == []

    with pytest.raises(ValueError, match="between 1 and 5"):
        get_customer_feedback(max_rating=6)

    with pytest.raises(ValueError, match="control"):
        save_manager_preference(manager_id="MGR-2154-01", preference_note="bad\x00note")

    with pytest.raises(ValueError, match="non-empty"):
        save_manager_preference(manager_id="MGR-2154-01")

    with pytest.raises(ValueError, match="priority"):
        assign_or_update_mywalmart_task(title="Bad priority", priority="BOGUS")

    with pytest.raises(ValueError, match="Unknown task_id"):
        assign_or_update_mywalmart_task(task_id="MW-TSK-DOES-NOT-EXIST", status="COMPLETED")


def test_bigquery_16_table_seed_alignment() -> None:
    total_rows = validate_seed_alignment()
    assert len(TABLE_SPECS) == 16
    assert total_rows >= 150


def test_store_operations_price_reorder_and_break_actions() -> None:
    # 1a. Missing required price adjustment details returns needs_input without mutating data
    missing = change_product_price(
        product_name="Kirkland Signature Organic Maple Syrup 1L",
        new_price_usd=11.98,
    )
    assert missing["status"] == "needs_input"
    assert set(missing["missing_fields"]) == {"reason_code", "reason_notes"}
    assert missing["policy_sop_id"] == "OW-POL-PRC-305"

    # 1b. Unknown product price change preview -> confirm commits cleanly and echoes product_name
    adhoc_preview = change_product_price(
        product_name="Kirkland Signature Organic Maple Syrup 1L",
        new_price_usd=11.98,
        reason_code="COMPETITOR_MATCH",
        reason_notes="Matching local club price on 1L organic syrup",
        confirm=False,
    )
    _assert_bq_meta(adhoc_preview, {"dim_skus"})
    assert adhoc_preview["status"] == "pending_confirmation"
    adhoc_token = adhoc_preview["confirmation_token"]
    assert adhoc_preview["preview"]["product_name"] == "Kirkland Signature Organic Maple Syrup 1L"

    adhoc_price = change_product_price(
        product_name="Kirkland Signature Organic Maple Syrup 1L",
        new_price_usd=11.98,
        reason_code="COMPETITOR_MATCH",
        reason_notes="Matching local club price on 1L organic syrup",
        confirm=True,
        confirmation_token=adhoc_token,
    )
    _assert_bq_meta(adhoc_price, {"dim_skus"})
    assert adhoc_price["status"] == "applied"
    assert adhoc_price["price_change"]["product_name"] == "Kirkland Signature Organic Maple Syrup 1L"
    assert adhoc_price["price_change"]["sku_id"] == adhoc_preview["preview"]["sku_id"]
    assert adhoc_price["price_change"]["new_price_usd"] == 11.98
    assert adhoc_price["price_change"]["reason_code"] == "COMPETITOR_MATCH"
    assert adhoc_price["price_change"]["catalog_match"] == "ad_hoc_store_item"

    # Token is single-use and cannot be replayed
    with pytest.raises(ValueError, match="confirmation_token"):
        change_product_price(
            product_name="Kirkland Signature Organic Maple Syrup 1L",
            new_price_usd=11.98,
            reason_code="COMPETITOR_MATCH",
            reason_notes="Matching local club price on 1L organic syrup",
            confirm=True,
            confirmation_token=adhoc_token,
        )

    # 2. Known catalog SKU price change: preview does NOT mutate dim_skus; confirm DOES update it
    known_preview = change_product_price(
        product_name="Safe Step Ice Melter",
        sku_id="SKU-552016802",
        new_price_usd=14.47,
        reason_code="ROLLBACK",
        reason_notes="Cold-snap seasonal rollback",
        confirm=False,
    )
    assert known_preview["status"] == "pending_confirmation"
    assert known_preview["preview"]["previous_price_usd"] == 15.97
    assert known_preview["preview"]["price_delta_usd"] == -1.5
    assert known_preview["preview"]["requires_market_manager_approval"] is False
    # Verify not mutated during preview
    assert search_skus(sku_ids=["SKU-552016802"])["skus"][0]["retail_price_usd"] == 15.97

    known_price = change_product_price(
        product_name="Safe Step Ice Melter",
        sku_id="SKU-552016802",
        new_price_usd=14.47,
        reason_code="ROLLBACK",
        reason_notes="Cold-snap seasonal rollback",
        confirm=True,
        confirmation_token=known_preview["confirmation_token"],
    )
    assert known_price["status"] == "applied"
    assert known_price["price_change"]["catalog_match"] == "matched_dim_skus"
    assert known_price["price_change"]["previous_price_usd"] == 15.97
    sku_after = search_skus(sku_ids=["SKU-552016802"])["skus"][0]
    assert sku_after["retail_price_usd"] == 14.47

    # 2b. >15% reduction requires market_manager_approval_id before previewing
    deep_cut_missing = change_product_price(
        product_name="Safe Step Ice Melter",
        sku_id="SKU-552016802",
        new_price_usd=10.00,
        reason_code="CVP_MARKDOWN",
        reason_notes="Clearance test exceeding 15% threshold",
        confirm=False,
    )
    assert deep_cut_missing["status"] == "needs_input"
    assert deep_cut_missing["requires_market_manager_approval"] is True
    assert "market_manager_approval_id" in deep_cut_missing["missing_fields"]

    deep_cut_preview = change_product_price(
        product_name="Safe Step Ice Melter",
        sku_id="SKU-552016802",
        new_price_usd=10.00,
        reason_code="CVP_MARKDOWN",
        reason_notes="Clearance test exceeding 15% threshold",
        market_manager_approval_id="MM-APR-2154-09",
        confirm=False,
    )
    assert deep_cut_preview["status"] == "pending_confirmation"
    assert deep_cut_preview["preview"]["requires_market_manager_approval"] is True
    assert deep_cut_preview["preview"]["market_manager_approval_id"] == "MM-APR-2154-09"

    # Mismatched parameters against preview token are rejected
    with pytest.raises(ValueError, match="does not match"):
        change_product_price(
            product_name="Safe Step Ice Melter",
            sku_id="SKU-552016802",
            new_price_usd=9.50,
            reason_code="CVP_MARKDOWN",
            reason_notes="Clearance test exceeding 15% threshold",
            market_manager_approval_id="MM-APR-2154-09",
            confirm=True,
            confirmation_token=deep_cut_preview["confirmation_token"],
        )

    # 3. Inventory re-order increments in_transit_qty for matched SKU and accepts ad-hoc items
    before_transit = int(sku_after["in_transit_qty"])
    reorder = submit_inventory_reorder(
        product_name="Safe Step Ice Melter",
        sku_id="SKU-552016802",
        order_quantity=24,
        delivery_priority="EXPEDITED",
        unit_of_measure="CASES",
    )
    _assert_bq_meta(reorder, {"dim_skus"})
    assert reorder["status"] == "submitted"
    assert reorder["reorder"]["updated_in_transit_qty"] == before_transit + 24

    adhoc_reorder = submit_inventory_reorder(
        product_name="Snow Shovel Heavy Duty 24-Inch",
        order_quantity=40,
        delivery_priority="EMERGENCY_NEXT_TRUCK",
    )
    assert adhoc_reorder["status"] == "submitted"
    assert adhoc_reorder["reorder"]["product_name"] == "Snow Shovel Heavy Duty 24-Inch"

    # 4. Move associates to break updates fact_associate_schedules
    brk = move_associates_to_break(
        associate_names_or_ids=["Hannah Kim", "Jordan Rivera"],
        break_type="EARLY_BREAK_VOLUME_FLEX",
        department_id="DEPT-09",
        reason="Low morning foot traffic in Hardlines",
    )
    _assert_bq_meta(brk, {"fact_associate_schedules"})
    assert brk["status"] == "updated"
    assert brk["count"] == 2
    by_name = {a["full_name"]: a for a in brk["associates_updated"]}
    assert by_name["Hannah Kim"]["new_status"] == "ON_BREAK"
    assert by_name["Hannah Kim"]["roster_match"] == "matched_schedule"
    assert by_name["Jordan Rivera"]["roster_match"] == "ad_hoc_associate"

    sched = get_associate_schedules(query="Hannah Kim")["associates"][0]
    assert sched["attendance_status"] == "ON_BREAK"

    # 5. Validation checks
    with pytest.raises(ValueError, match="greater than 0"):
        change_product_price(product_name="Bad Price Item", new_price_usd=-5.0)
    with pytest.raises(ValueError, match="between 1 and 50000"):
        submit_inventory_reorder(product_name="Zero Qty", order_quantity=0)
    with pytest.raises(ValueError, match="break_type"):
        move_associates_to_break(associate_names_or_ids=["Hannah Kim"], break_type="INVALID")


def test_modify_associate_schedule_actions() -> None:
    # 1. UPDATE_SHIFT: modify start/end times and zone for Derek Holloway
    upd = modify_associate_schedule(
        action="UPDATE_SHIFT",
        associate_name_or_id="Derek Holloway",
        scheduled_start="07:00",
        scheduled_end="16:30",
        current_assigned_zone="ACC Bays 1-3 (Cross-Trained Flex)",
        reason="Cover ACC morning TIA gap",
    )
    _assert_bq_meta(upd, {"fact_associate_schedules"})
    assert upd["status"] == "updated"
    assert upd["associate"]["scheduled_start"] == "07:00"
    assert upd["associate"]["scheduled_end"] == "16:30"
    assert upd["associate"]["scheduled_hours"] == 9.5
    assert upd["overtime_checks"][0]["overtime_risk"] is False

    # 2. ADD_SHIFT: add a brand-new associate (including overnight wrap check)
    added = modify_associate_schedule(
        action="ADD_SHIFT",
        associate_name_or_id="Casey Morgan",
        scheduled_start="21:00",
        scheduled_end="06:00",
        department_id="DEPT-92",
        role_title="Overnight Stocking Associate",
        current_assigned_zone="Receiving Dock Door 6",
        certifications="FORKLIFT_PLE",
        reason="Extra overnight tire/winter freight support",
    )
    _assert_bq_meta(added, {"fact_associate_schedules"})
    assert added["status"] == "added"
    new_id = added["associate"]["associate_id"]
    assert added["associate"]["scheduled_hours"] == 9.0
    assert get_associate_schedules(query=new_id)["count"] == 1

    # 3. SWAP_SHIFT: swap Samira Malik (13:00-22:00) and Owen Brooks (07:00-16:00)
    swapped = modify_associate_schedule(
        action="SWAP_SHIFT",
        associate_name_or_id="Samira Malik",
        swap_with_associate="Owen Brooks",
        reason="Bring TIA tech onto morning shift",
    )
    _assert_bq_meta(swapped, {"fact_associate_schedules"})
    assert swapped["status"] == "swapped"
    by_name = {a["full_name"]: a for a in swapped["associates"]}
    assert by_name["Samira Malik"]["scheduled_start"] == "07:00"
    assert by_name["Samira Malik"]["scheduled_end"] == "16:00"
    assert by_name["Owen Brooks"]["scheduled_start"] == "13:00"
    assert by_name["Owen Brooks"]["scheduled_end"] == "22:00"

    # 4. REMOVE_SHIFT: remove newly added Casey Morgan
    removed = modify_associate_schedule(
        action="REMOVE_SHIFT",
        associate_name_or_id=new_id,
        reason="Shift no longer needed",
    )
    _assert_bq_meta(removed, {"fact_associate_schedules"})
    assert removed["status"] == "removed"
    assert removed["removed_shift"]["full_name"] == "Casey Morgan"
    assert get_associate_schedules(query=new_id)["count"] == 0

    # 5. Validation checks
    with pytest.raises(ValueError, match="HH:MM"):
        modify_associate_schedule(
            action="UPDATE_SHIFT",
            associate_name_or_id="Derek Holloway",
            scheduled_start="7am",
        )
    with pytest.raises(ValueError, match="swap_with_associate"):
        modify_associate_schedule(action="SWAP_SHIFT", associate_name_or_id="Derek Holloway")


def test_dynamic_date_shift_and_calendar_rollover(monkeypatch: pytest.MonkeyPatch) -> None:
    from walmart_ops_mcp.tools import get_department_performance, search_one_walmart_kb

    today_str = current_store_date().isoformat()
    depts = get_department_performance()["departments"]
    assert all(d["shift_date"] == today_str for d in depts)
    ctx = get_manager_daily_brief_context()
    assert today_str in ctx["manager_profiles"][0]["brief_snapshot_id"]

    # Simulate calendar rolling forward to a future demo date without restarting the server
    monkeypatch.setenv("DEMO_DATE_OVERRIDE", "2027-02-10")
    future_depts = get_department_performance()["departments"]
    assert all(d["shift_date"] == "2027-02-10" for d in future_depts)
    future_cal = get_calendar_and_external_signals(event_date="2027-02-10")
    assert len(future_cal["calendar_events"]) >= 4
    # Static One Walmart SOP effective dates must NOT be shifted
    kb_docs = search_one_walmart_kb(query="OW-SOP-ACC-104")["articles"]
    assert kb_docs[0]["effective_date"] == "2026-03-01"
