"""The list of tools the agent may use, and one safe way to run them.

Each entry maps a tool name to (the Python function, the definition sent to the
model). The model only ever *asks* for a tool by name; this file decides what runs.
"""

from agent.kb import SEARCH_KB_TOOL, search_kb
from agent.tools.bookings import (CANCEL_BOOKING_TOOL, LOOKUP_BOOKING_TOOL, UPDATE_VEHICLE_TOOL,
                                  cancel_booking, lookup_booking, update_vehicle)
from agent.tools.escalation import ESCALATE_TO_HUMAN_TOOL, escalate_to_human
from agent.tools.refunds import ISSUE_REFUND_TOOL, issue_refund

TOOLS = {
    "lookup_booking": (lookup_booking, LOOKUP_BOOKING_TOOL),
    "cancel_booking": (cancel_booking, CANCEL_BOOKING_TOOL),
    "issue_refund": (issue_refund, ISSUE_REFUND_TOOL),
    "update_vehicle": (update_vehicle, UPDATE_VEHICLE_TOOL),
    "escalate_to_human": (escalate_to_human, ESCALATE_TO_HUMAN_TOOL),
    "search_kb": (search_kb, SEARCH_KB_TOOL),
}


def tool_definitions():
    """The definitions sent to the model with every request."""
    return [definition for _, definition in TOOLS.values()]


def run_tool(name, tool_input):
    """Run a tool by name. Returns (result dict, is_error). Never raises."""
    if name not in TOOLS:
        return {"error": f"Unknown tool: {name}. Available tools: {', '.join(TOOLS)}."}, True
    function, definition = TOOLS[name]
    try:
        result = function(**tool_input)
    except TypeError:
        # Wrong or missing arguments: tell the model, so it can correct the call.
        expected = ", ".join(definition["input_schema"]["required"])
        return {"error": f"Wrong arguments for {name}. Expected: {expected}."}, True
    except Exception:
        # A bug or database problem must not crash the chat. The error result is logged like any other.
        return {"error": f"{name} failed unexpectedly. Please try again or ask for a colleague."}, True
    return result, "error" in result
