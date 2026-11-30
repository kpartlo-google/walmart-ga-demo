"""Domain MCP tools for Walmart Store #2154 Operations, Daily Brief, One Walmart KB, MyWalmart & Teams."""

from __future__ import annotations

from walmart_ops_mcp.tools.collaboration_actions import (
    assign_or_update_mywalmart_task,
    log_shift_handoff_note,
    save_manager_preference,
    send_teams_chat,
)
from walmart_ops_mcp.tools.daily_brief_context import (
    get_calendar_and_external_signals,
    get_communications_and_amp,
    get_customer_feedback,
    get_manager_daily_brief_context,
)
from walmart_ops_mcp.tools.inventory_and_logistics import (
    get_inbound_truck_manifests,
    search_skus,
)
from walmart_ops_mcp.tools.mywalmart_and_kb import (
    get_mywalmart_tasks,
    get_shift_handoff_notes,
    search_one_walmart_kb,
)
from walmart_ops_mcp.tools.performance_and_people import (
    get_associate_schedules,
    get_department_performance,
)
from walmart_ops_mcp.tools.price_adjustment_actions import (
    change_product_price,
)
from walmart_ops_mcp.tools.schedule_actions import (
    modify_associate_schedule,
)
from walmart_ops_mcp.tools.store_operations_actions import (
    move_associates_to_break,
    submit_inventory_reorder,
)

__all__ = [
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
    "send_teams_chat",
    "log_shift_handoff_note",
    "save_manager_preference",
    "assign_or_update_mywalmart_task",
    "change_product_price",
    "submit_inventory_reorder",
    "move_associates_to_break",
    "modify_associate_schedule",
]
