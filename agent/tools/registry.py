"""The list of tools the agent may use, and one safe way to run them.

Each entry maps a tool name to (the Python function, the definition sent to the
model). The model only ever *asks* for a tool by name; this file decides what runs.
"""

from agent.tools.bookings import LOOKUP_BOOKING_TOOL, lookup_booking

TOOLS = {
    "lookup_booking": (lookup_booking, LOOKUP_BOOKING_TOOL),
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
