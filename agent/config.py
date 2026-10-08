"""Settings shared by the seed script, the tools and the agent loop."""

from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# --- The model -------------------------------------------------------------
# Claude Sonnet 5.5, the current Sonnet (checked against Anthropic's docs on 2026-10-08).
MODEL = "claude-sonnet-5-5"
# How hard the model thinks before replying. "low" is Anthropic's suggested
# starting point for chat: quick replies, and it skips thinking on simple messages.
EFFORT = "low"
# Ceiling on tokens per model reply. The model's (hidden) thinking counts too,
# so this leaves room for both. You only pay for tokens actually used.
MAX_TOKENS = 4096

# --- The agent loop --------------------------------------------------------
# Hard cap on model calls for one driver message, so a confused model can't
# loop forever (and run up a bill) calling tools.
MAX_TURNS = 8

# --- Data and time ---------------------------------------------------------
DB_PATH = ROOT / "data" / "store.db"
LOGS_DIR = ROOT / "logs"
SYSTEM_PROMPT_PATH = ROOT / "agent" / "prompts" / "system.md"

# The agent's "current time" is fixed, so seeded bookings are always the same
# distance from "now" and tests never depend on the real clock. UK local time.
NOW = datetime(2026, 10, 5, 10, 0)

# --- Policy numbers (illustrative; enforced in tool code from Thursday) ----
PROBLEM_REFUND_APPROVAL_THRESHOLD_GBP = 40
FREE_CANCELLATION_HOURS = 24
