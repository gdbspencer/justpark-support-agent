"""Settings shared by the seed script now and by the agent later."""

from datetime import datetime
from pathlib import Path

# The agent's "current time" is fixed, so seeded bookings are always the same
# distance from "now" and tests never depend on the real clock. UK local time.
NOW = datetime(2026, 10, 5, 10, 0)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "store.db"
