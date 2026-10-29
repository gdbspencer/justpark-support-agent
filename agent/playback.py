"""Play scripted driver turns against the agent. The demos and the golden set both use this.

Each conversation runs on a fresh copy of the seeded database in a temporary folder, so
data/store.db never changes and every conversation starts from the same state. Every event
is kept in memory, in order, with the number of the driver turn it happened in, so the
golden set can grade it. What's saved (the log and the transcript) is masked like the
chat's log.
"""

import shutil
import textwrap
import time
from pathlib import Path

from agent import config, loop
from agent.chat import describe_call, summarise_result
from agent.conversation_log import ConversationLog, mask_text
from data.seed import build_database


class SeededDatabases:
    """The seeded database, built once in `folder`, and a fresh copy for each conversation."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.seeded = self.folder / "seeded.db"
        build_database(self.seeded)
        self.copies = 0

    def fresh_copy(self):
        """Point the agent at a new copy of the seeded database, and return its path."""
        self.copies += 1
        config.DB_PATH = self.folder / f"conversation-{self.copies}.db"
        shutil.copy(self.seeded, config.DB_PATH)
        return config.DB_PATH


class Conversation:
    """One scripted conversation. say() plays a driver turn; everything that happens is kept."""

    def __init__(self, client, source, labels=None):
        self.client, self.source, self.labels = client, source, labels
        self.log = ConversationLog()
        self.id = self.log.path.stem            # also the conversation's session in Langfuse
        self.messages = []                      # the history the agent sees
        self.events = []                        # (driver turn, kind, details), in order, unmasked
        self.replies = []                       # the agent's reply to each driver turn
        self.calls = []                         # each model call's tokens, latency and cost
        self.turn_ms = []                       # how long each driver turn took
        self.transcript = []                    # markdown, masked

    def say(self, text):
        """Play one driver turn and return the agent's reply."""
        turn = len(self.replies) + 1
        self.transcript.append(f"**Driver:** {for_markdown(text)}\n")
        self.log.write("user", text=text)
        self.messages.append({"role": "user", "content": text})
        activity = []

        def on_event(kind, **details):
            self.log.write(kind, **details)
            self.events.append((turn, kind, details))
            if kind == "model_call":
                self.calls.append(details)
            elif kind == "tool_call":
                activity.append(describe_call(details["name"], details["input"]))
            elif kind == "tool_result":
                activity.append(mask_text(summarise_result(details["result"], details["is_error"])))
            elif kind == "auto_escalation":
                activity.append(f"  ! passed to a colleague automatically: {details['ticket']} ({details['reason']})")
            elif kind in ("error", "max_turns_hit"):
                activity.append(f"  ! {kind}: {mask_text(str(details))}")

        started = time.monotonic()
        reply = loop.run_turn(self.messages, client=self.client, on_event=on_event,
                              conversation_id=self.id, source=self.source, labels=self.labels)
        self.turn_ms.append(round((time.monotonic() - started) * 1000))
        self.log.write("turn_latency", latency_ms=self.turn_ms[-1])     # so a later report can include it
        self.replies.append(reply)
        if activity:
            # A code block shows tool lines exactly as the terminal chat does; long ones are wrapped.
            lines = [textwrap.fill(line, width=100, subsequent_indent="      ") for line in activity]
            self.transcript.append("```text\n" + "\n".join(lines) + "\n```\n")
        self.transcript.append(f"**Agent:**\n\n{for_markdown(reply)}\n")
        return reply

    def waiting_for_yes(self):
        """Whether a tool in the last driver turn is waiting for the driver to confirm a change."""
        turn = len(self.replies)
        return any(event_turn == turn and kind == "tool_result" and details["result"].get("needs_confirmation")
                   for event_turn, kind, details in self.events)

    def numbers(self):
        """The per-call and per-turn numbers, for cost and latency reports."""
        return {"id": self.id, "calls": self.calls, "turn_ms": self.turn_ms}


def for_markdown(text):
    """Mask personal details, and stop the masks' *** being read as bold or italic."""
    return mask_text(text).replace("***", r"\*\*\*")
