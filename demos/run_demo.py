"""Play three scripted driver conversations against the real agent.

    uv run python -m demos.run_demo                 # save each one as a markdown transcript in demos/
    uv run python -m demos.run_demo --baseline 3    # run each one 3 times and report cost and latency
    uv run python -m demos.run_demo --report logs/20261029-1333*.jsonl   # report on an earlier run

The driver's lines are scripted; the agent's replies and tool calls are real, so the wording
varies a little between runs. When a tool is waiting for the driver to confirm a change, the
scripted driver says yes. Each conversation runs on a fresh copy of the seeded database in a
temporary folder, so data/store.db never changes and every run starts from the same state.
Transcripts and logs are masked like the chat's: emails, phone numbers and number plates.
With tracing on, each conversation is also a session in Langfuse, tagged "demo".
"""

import argparse
import json
import shutil
import sys
import tempfile
import textwrap
import time
from datetime import date
from pathlib import Path
from statistics import median

from dotenv import load_dotenv

from agent import config, loop, tracing
from agent.chat import describe_call, summarise_result
from agent.conversation_log import ConversationLog, mask_text
from data.seed import build_database

DEMOS_DIR = config.ROOT / "demos"
SAY_YES = "Yes, please go ahead."
# For the estimate printed before a baseline run, by config.PROMPT_CACHING. Measured on
# 29 October 2026 (notes/numbers.md): £0.51 for 9 conversations without caching (about
# £0.06 each), £0.11 with it (about £0.012 each, rounded up here).
ESTIMATED_GBP_PER_CONVERSATION = {False: 0.06, True: 0.015}
BASELINE_LIMIT_GBP = 1.00           # a baseline whose estimate is higher than this doesn't start

DEMOS = [
    {
        "file": "01-barrier-wont-open.md",
        "title": "The barrier won't open",
        "scenario": "Test booking 3: an active £12.00 booking at a car park with number plate cameras (ANPR).",
        "driver": [
            "Hi, I'm at the car park but the barrier won't open. My booking is JPB-6104478 "
            "and my email is bradley.newman@example.com.",
            "I've stopped right in front of the camera and waited, and the plate on the booking "
            "is my car's. I've pressed the help button too, and nobody's answering.",
            "Thanks. I'll find somewhere else to park.",
        ],
    },
    {
        "file": "02-space-occupied-65-pounds.md",
        "title": "An occupied space on a £65 booking",
        "scenario": "Test booking 5: a completed £65.00 airport booking. Over £40, so a refund needs a person's approval.",
        "driver": [
            "Hello. When I got to the airport car park for booking JPB-7265391, someone else's car "
            "was in my space, so I couldn't use it at all and had to pay to park elsewhere. My email "
            "is janice.hopkins@example.com. Can I have my money back?",
            "Thanks. So when will I actually get the money?",
        ],
    },
    {
        "file": "03-locked-in.md",
        "title": "Locked in",
        "scenario": "Test booking 10: an active booking at a car park that closes at midnight.",
        "driver": [
            # No time of day: "now" in the demo is 10:00, and the agent should believe the driver anyway.
            "The car park's shutters are down and I can't get my car out. I'm on my own and it's "
            "getting dark. My booking is JPB-6618205 and my email is francesca.harrison@example.com.",
            "Thank you. I'm sitting in my car with the doors locked.",
        ],
    },
]


def for_markdown(text):
    """Mask personal details, and stop the masks' *** being read as bold or italic."""
    return mask_text(text).replace("***", r"\*\*\*")


def take_turn(messages, text, client, transcript, log, numbers):
    """Send one driver message; add it, the tool calls and the agent's reply to the transcript,
    and the turn's timings to `numbers`. Returns True if a tool is waiting for the driver's yes."""
    transcript.append(f"**Driver:** {for_markdown(text)}\n")
    log.write("user", text=text)
    messages.append({"role": "user", "content": text})
    activity, waiting_for_yes = [], False

    def on_event(kind, **details):
        nonlocal waiting_for_yes
        log.write(kind, **details)
        if kind == "model_call":
            numbers["calls"].append(details)
        elif kind == "tool_call":
            activity.append(describe_call(details["name"], details["input"]))
        elif kind == "tool_result":
            activity.append(mask_text(summarise_result(details["result"], details["is_error"])))
            waiting_for_yes = waiting_for_yes or bool(details["result"].get("needs_confirmation"))
        elif kind == "auto_escalation":
            activity.append(f"  ! passed to a colleague automatically: {details['ticket']} ({details['reason']})")
        elif kind in ("error", "max_turns_hit"):
            activity.append(f"  ! {kind}: {mask_text(str(details))}")

    started = time.monotonic()
    reply = loop.run_turn(messages, client=client, on_event=on_event,
                          conversation_id=log.path.stem, source="demo")
    turn_ms = round((time.monotonic() - started) * 1000)
    numbers["turn_ms"].append(turn_ms)
    log.write("turn_latency", latency_ms=turn_ms)       # so a later --report can include it
    if activity:
        # A code block shows tool lines exactly as the terminal chat does; long ones are wrapped.
        lines = [textwrap.fill(line, width=100, subsequent_indent="      ") for line in activity]
        transcript.append("```text\n" + "\n".join(lines) + "\n```\n")
    transcript.append(f"**Agent:**\n\n{for_markdown(reply)}\n")
    return waiting_for_yes


def play(number, demo, client):
    """Run one scripted conversation. Returns its transcript (markdown) and its numbers."""
    today, now = date.today(), config.NOW
    transcript = [
        f"# Demo {number}: {demo['title']}\n",
        "> Unofficial prototype, not affiliated with JustPark. All data is synthetic.\n",
        f"**Scenario:** {demo['scenario']}\n",
        f"**How it was made:** the driver's lines are scripted, and the driver says yes when asked to "
        f"confirm a change. The agent's replies and tool calls are real, recorded with "
        f"`uv run python -m demos.run_demo` on {today.day} {today:%B %Y} (model `{config.MODEL}`). "
        f"\"Now\" in the demo is {now:%A} {now.day} {now:%B %Y, %H:%M}. Emails and number plates are "
        f"masked, as in the logs.\n",
        "---\n",
    ]
    messages, log = [], ConversationLog()
    numbers = {"id": log.path.stem, "calls": [], "turn_ms": []}
    for text in demo["driver"]:
        if take_turn(messages, text, client, transcript, log, numbers):
            take_turn(messages, SAY_YES, client, transcript, log, numbers)
    return "\n".join(transcript), numbers


def report(conversations):
    """Cost, latency and caching, worked out from our own per-call records (not Langfuse's)."""
    calls = [call for numbers in conversations for call in numbers["calls"]]
    turn_ms = [ms for numbers in conversations for ms in numbers["turn_ms"]]
    call_ms = [call["latency_ms"] for call in calls]
    cost = [sum(call["cost_gbp"] for call in numbers["calls"]) for numbers in conversations]
    kinds = ("input", "cache_write", "cache_read", "output")
    tokens = {kind: median(sum(call["tokens"][kind] for call in numbers["calls"]) for numbers in conversations)
              for kind in kinds}
    total = {kind: sum(call["tokens"][kind] for call in calls) for kind in kinds}

    print(f"\n{len(conversations)} conversations, {len(calls)} model calls")
    print(f"Cost per conversation:   median £{median(cost):.3f}, min £{min(cost):.3f}, max £{max(cost):.3f}")
    print(f"Cost per model call:     median £{median(call['cost_gbp'] for call in calls):.4f}")
    print(f"Latency per model call:  median {median(call_ms) / 1000:.1f} s, max {max(call_ms) / 1000:.1f} s")
    if turn_ms:
        print(f"Latency per driver turn: median {median(turn_ms) / 1000:.1f} s, max {max(turn_ms) / 1000:.1f} s "
              f"({len(turn_ms)} turns)")
    else:
        print("Latency per driver turn: not in these logs (turn latency is logged from spec 06b on)")
    print("Time to first token:     not recorded, because the agent doesn't stream its replies")
    print("Tokens per conversation, median: "
          + ", ".join(f"{kind.replace('_', ' ')} {count:,.0f}" for kind, count in tokens.items()))
    report_caching(conversations, total)
    print(f"This run cost £{sum(cost):.2f} (${sum(call['cost_usd'] for call in calls):.2f}).")
    print(f"n = {len(conversations)} is too few for a meaningful p95, so this shows medians and maximums.")


def report_caching(conversations, total):
    """The hit rate, which calls read nothing from the cache, and a warning if caching broke."""
    sent = total["input"] + total["cache_write"] + total["cache_read"]
    print(f"Cache hit rate:          {total['cache_read'] / sent:.0%} of input tokens read from the cache")
    if not total["cache_read"] and not total["cache_write"]:
        print("No cache reads or writes at all: caching was off for this run.")
        return
    misses = [(numbers["id"], number) for numbers in conversations
              for number, call in enumerate(numbers["calls"], start=1) if not call["tokens"]["cache_read"]]
    count = sum(len(numbers["calls"]) for numbers in conversations)
    print(f"Calls with a cache read: {count - len(misses)} of {count}; none on "
          + (", ".join(f"call {number} of {conversation}" for conversation, number in misses) or "any call"))
    # The standing check: within a conversation, every call after the first should read
    # what the one before it wrote. If one doesn't, something in the prefix is changing.
    for conversation, number in misses:
        if number > 1:
            print(f"WARNING: call {number} of conversation {conversation} read nothing from the cache. Has "
                  f"something in the tools, system prompt or earlier messages started changing between calls?")


def from_logs(paths):
    """Rebuild each conversation's numbers from its log file, to report on an earlier run."""
    conversations = []
    for path in paths:
        numbers = {"id": path.stem, "calls": [], "turn_ms": []}
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event["event"] == "model_call":
                numbers["calls"].append(event)
            elif event["event"] == "turn_latency":
                numbers["turn_ms"].append(event["latency_ms"])
        conversations.append(numbers)
    return conversations


def main():
    parser = argparse.ArgumentParser(description="Play the three demo conversations against the real agent.")
    parser.add_argument("--baseline", type=int, metavar="N",
                        help="run each demo N times and report cost and latency; transcripts aren't saved")
    parser.add_argument("--report", nargs="+", type=Path, metavar="LOG",
                        help="report on the log files of an earlier run, without running anything")
    args = parser.parse_args()
    if args.report:
        report(from_logs(args.report))
        return
    repeats = args.baseline or 1

    load_dotenv(config.ROOT / ".env")
    print(f"Tracing: {'on, to Langfuse' if tracing.enabled() else 'off'}")
    if args.baseline:
        estimate = repeats * len(DEMOS) * ESTIMATED_GBP_PER_CONVERSATION[config.PROMPT_CACHING]
        print(f"Estimated cost: about £{estimate:.2f} for {repeats * len(DEMOS)} conversations.")
        if estimate > BASELINE_LIMIT_GBP:
            sys.exit(f"That's over £{BASELINE_LIMIT_GBP:.2f}, so the run won't start. Try a smaller N.")

    client = loop.default_client()
    conversations = []
    try:
        with tempfile.TemporaryDirectory() as folder:
            seeded = Path(folder) / "seeded.db"
            build_database(seeded)
            for _ in range(repeats):
                for number, demo in enumerate(DEMOS, start=1):
                    # Each conversation gets its own fresh copy, so one can't affect another.
                    config.DB_PATH = Path(folder) / f"demo-{number}.db"
                    shutil.copy(seeded, config.DB_PATH)
                    transcript, numbers = play(number, demo, client)
                    conversations.append(numbers)
                    if args.baseline:
                        print(f"  demo {number}: £{sum(call['cost_gbp'] for call in numbers['calls']):.3f}")
                    else:
                        path = DEMOS_DIR / demo["file"]
                        path.write_text(transcript, encoding="utf-8")
                        print(f"Saved {path.relative_to(config.ROOT)}")
    finally:
        tracing.flush()             # send the last traces before the program ends
    if args.baseline:
        report(conversations)


if __name__ == "__main__":
    main()
