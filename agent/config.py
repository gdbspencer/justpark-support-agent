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

# --- What a model call costs ------------------------------------------------
# Our code works out the cost of every call from these, rather than trusting the tracing
# tool to know the model's price. US dollars per million tokens for Claude Sonnet 5.5,
# from Anthropic's pricing page (platform.claude.com/docs/en/about-claude/pricing),
# checked 28 October and again 29 October 2026. Cache writes are the 5-minute rate
# (1-hour writes cost $4); cache reads are 0.05x the input price on this model.
PRICES_USD_PER_MILLION_TOKENS = {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.10}
# Approximate, for reporting only: the European Central Bank's reference rates for
# 28 October 2026 (0.83785 GBP and 1.1133 USD per euro).
USD_TO_GBP = 0.7526

# Prompt caching: the API keeps the start of each request (tool definitions, then the
# system prompt, then the conversation so far) for 5 minutes and charges 5% of the input
# price to read it back. False sends no cache markers at all, as before spec 06b.
PROMPT_CACHING = True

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
