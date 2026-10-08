"""Conversation logs: one JSON line per event in logs/YYYYMMDD-HHMMSS.jsonl.

Personal details are masked before anything is written: emails, phone numbers
and vehicle registrations. Logs are for debugging, not a second copy of customer data.
"""

import json
import re
from datetime import datetime
from pathlib import Path

from agent import config

EMAIL = re.compile(r"\b([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
# UK numbers: 07700 900123, 020 7946 0123, +44 7700 900123 ...
PHONE = re.compile(r"(?<![\w-])(?:\+44\s?|0)\d{2,4}[ -]?\d{3,4}[ -]?\d{3,4}(?!\w)")
# Current UK plates: AB12 CDE (the space is optional)
PLATE = re.compile(r"\b([A-Z]{2}\d{2}) ?[A-Z]{3}\b", re.IGNORECASE)


def mask_phone(match):
    number = match.group(0)
    return number[:3] + re.sub(r"\d", "*", number[3:])          # 07700 900123 -> 077** ******


def mask_text(text):
    text = EMAIL.sub(lambda m: f"{m.group(1)}***@{m.group(2)}", text)   # j***@example.com
    text = PHONE.sub(mask_phone, text)
    return PLATE.sub(lambda m: f"{m.group(1).upper()} ***", text)       # AB12 ***


def mask(value):
    """Mask every string inside a value, however deeply nested."""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {key: mask(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask(item) for item in value]
    return value


class ConversationLog:
    """Appends masked events for one conversation. The file appears on the first event."""

    def __init__(self, directory=None):
        directory = Path(directory or config.LOGS_DIR)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = directory / f"{stamp}.jsonl"
        suffix = 2
        while self.path.exists():                # two conversations in the same second
            self.path = directory / f"{stamp}-{suffix}.jsonl"
            suffix += 1

    def write(self, event, **details):
        # Logs use the real clock: they record when things actually happened.
        record = {"ts": datetime.now().isoformat(timespec="seconds"), "event": event, **mask(details)}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
