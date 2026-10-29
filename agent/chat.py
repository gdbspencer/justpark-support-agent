"""Terminal chat with the support agent.

    uv run python -m agent.chat

Type as the driver. Tool calls appear in dim text so you can see what the agent
does behind each reply. /reset starts a new conversation, /quit exits.
"""

from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from agent import config, tracing
from agent.conversation_log import ConversationLog, mask, mask_text
from agent.loop import run_turn

BANNER = "JustPark support agent: unofficial prototype, not affiliated with JustPark. All data is synthetic."
HELP = "Type a message as the driver. /reset starts a new conversation, /quit exits."


def describe_call(name, tool_input):
    """→ lookup_booking(booking_ref=JPB-6104478, email=b***@example.com)"""
    arguments = ", ".join(f"{key}={value}" for key, value in mask(tool_input).items())
    return f"→ {name}({arguments})"


def summarise_result(result, is_error):
    """One line about what the tool returned."""
    if is_error:
        return f"  ✗ {result.get('error', 'error')}"
    if result.get("needs_confirmation"):
        return "  ? nothing changed yet: waiting for the driver to say yes"
    if "ticket" in result:
        return f"  ✓ ticket {result['ticket']} ({result['category']}, {result['urgency']})"
    if "space" in result:
        space = result["space"]
        return f"  ✓ {result['status']} {result['booking_type']} at {space['title']} (access: {space['access_type']})"
    if "results" in result:
        found = ", ".join(article["doc_id"] for article in result["results"])
        return f"  ✓ help centre: {found or 'nothing matched'}"
    if "message" in result:
        return f"  ✓ {result['message']}"
    return "  ✓ done"


def make_event_handler(console, log):
    """Everything the loop reports is logged; tool activity and errors are also shown."""
    def on_event(kind, **details):
        log.write(kind, **details)
        if kind == "tool_call":
            line = describe_call(details["name"], details["input"])
        elif kind == "tool_result":
            line = mask_text(summarise_result(details["result"], details["is_error"]))
        elif kind == "error":
            line = f"  ! {mask_text(details['message'])}"
        elif kind == "max_turns_hit":
            line = f"  ! stopped after {details['max_turns']} model calls (MAX_TURNS)"
        elif kind == "auto_escalation":
            line = f"  ! passed to a colleague automatically: {details['ticket']} (reason: {details['reason']})"
        else:
            return
        # markup=False: show the text exactly as it is, even if it contains [brackets]
        console.print(line, style="dim", markup=False, highlight=False)
    return on_event


def main():
    load_dotenv(config.ROOT / ".env")
    console = Console()
    console.print(Panel(BANNER, style="bold"))
    traced = "on, to Langfuse" if tracing.enabled() else "off"
    console.print(f"{HELP}\nModel: {config.MODEL}  ·  'Now' is {config.NOW:%a %d %b %Y %H:%M}  ·  "
                  f"Tracing: {traced}\n", style="dim")
    try:
        converse(console)
    finally:
        tracing.flush()            # send the last turn's trace before the program ends
    console.print("Bye.", style="dim")


def converse(console):
    """Read the driver's messages and reply, until /quit or Ctrl+D."""
    messages, log = [], ConversationLog()
    while True:
        try:
            text = console.input("[bold cyan]You:[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/reset":
            messages, log = [], ConversationLog()
            console.print("New conversation started.\n", style="dim")
            continue

        log.write("user", text=text)
        messages.append({"role": "user", "content": text})
        with console.status("Thinking…"):
            # The log file's name is the conversation's id, so its trace and its log match.
            reply = run_turn(messages, on_event=make_event_handler(console, log),
                             conversation_id=log.path.stem, source="chat")
        console.print(Panel(Markdown(reply), title="Support", title_align="left", border_style="green"))
        console.print()


if __name__ == "__main__":
    main()
