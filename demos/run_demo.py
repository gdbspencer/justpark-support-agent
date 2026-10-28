"""Play three scripted driver conversations against the real agent, and save each one as a
markdown transcript in demos/.

    uv run python -m demos.run_demo

The driver's lines are scripted; the agent's replies and tool calls are real, so the wording
varies a little between runs. When a tool is waiting for the driver to confirm a change, the
scripted driver says yes. Each conversation runs on a fresh copy of the seeded database in a
temporary folder, so data/store.db never changes and every run starts from the same state.
Transcripts are masked like the logs: emails, phone numbers and number plates.
"""

import shutil
import tempfile
import textwrap
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from agent import config, loop
from agent.chat import describe_call, summarise_result
from agent.conversation_log import mask_text
from data.seed import build_database

DEMOS_DIR = config.ROOT / "demos"
SAY_YES = "Yes, please go ahead."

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


def take_turn(messages, text, client, transcript):
    """Send one driver message; add it, the tool calls and the agent's reply to the transcript.
    Returns True if a tool is waiting for the driver to confirm a change."""
    transcript.append(f"**Driver:** {for_markdown(text)}\n")
    messages.append({"role": "user", "content": text})
    activity, waiting_for_yes = [], False

    def on_event(kind, **details):
        nonlocal waiting_for_yes
        if kind == "tool_call":
            activity.append(describe_call(details["name"], details["input"]))
        elif kind == "tool_result":
            activity.append(mask_text(summarise_result(details["result"], details["is_error"])))
            waiting_for_yes = waiting_for_yes or bool(details["result"].get("needs_confirmation"))
        elif kind == "auto_escalation":
            activity.append(f"  ! passed to a colleague automatically: {details['ticket']} ({details['reason']})")
        elif kind in ("error", "max_turns_hit"):
            activity.append(f"  ! {kind}: {mask_text(str(details))}")

    reply = loop.run_turn(messages, client=client, on_event=on_event)
    if activity:
        # A code block shows tool lines exactly as the terminal chat does; long ones are wrapped.
        lines = [textwrap.fill(line, width=100, subsequent_indent="      ") for line in activity]
        transcript.append("```text\n" + "\n".join(lines) + "\n```\n")
    transcript.append(f"**Agent:**\n\n{for_markdown(reply)}\n")
    return waiting_for_yes


def play(number, demo, client):
    """Run one scripted conversation and return its transcript as markdown."""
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
    messages = []
    for text in demo["driver"]:
        if take_turn(messages, text, client, transcript):
            take_turn(messages, SAY_YES, client, transcript)
    return "\n".join(transcript)


def main():
    load_dotenv(config.ROOT / ".env")
    client = loop.default_client()
    with tempfile.TemporaryDirectory() as folder:
        seeded = Path(folder) / "seeded.db"
        build_database(seeded)
        for number, demo in enumerate(DEMOS, start=1):
            # Each demo gets its own fresh copy, so one demo's refunds or tickets can't affect another.
            config.DB_PATH = Path(folder) / f"demo-{number}.db"
            shutil.copy(seeded, config.DB_PATH)
            path = DEMOS_DIR / demo["file"]
            path.write_text(play(number, demo, client), encoding="utf-8")
            print(f"Saved {path.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
