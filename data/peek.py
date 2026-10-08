"""Look at bookings in data/store.db. Read-only.

    uv run python -m data.peek                 five bookings with different statuses
    uv run python -m data.peek JPB-4821937     one or more bookings by reference
"""

import sqlite3
import sys

from rich.console import Console
from rich.table import Table

from agent.config import DB_PATH

BOOKING_SQL = """
    SELECT b.booking_ref, d.email, b.status, b.booking_type, s.title, b.start_at, b.end_at,
           b.next_billing_date, b.total_gbp,
           (SELECT GROUP_CONCAT(r.kind || ' ' || r.status || ' £' || printf('%.2f', r.amount_gbp), '; ')
              FROM refunds r WHERE r.booking_ref = b.booking_ref) AS refunds
    FROM bookings b
    JOIN drivers d USING (driver_id)
    JOIN spaces s USING (space_id)
"""

# One booking of each status, plus a monthly one. Test cases are skipped so we see ordinary data.
SAMPLE_SQL = BOOKING_SQL + """
    WHERE b.booking_ref IN (
        SELECT MIN(booking_ref) FROM bookings
        WHERE booking_ref NOT IN ('JPB-4821937','JPB-5530214','JPB-6104478','JPB-3987052','JPB-7265391',
                                  'JPB-2849603','JPB-8173625','JPB-1496830','JPB-9052741','JPB-6618205')
        GROUP BY status, booking_type
        HAVING booking_type = 'reservation' OR status = 'active')
    ORDER BY b.status, b.booking_type
"""


def show_bookings(refs=None, db_path=DB_PATH):
    """Print bookings: the given references, or a sample of five if none are given."""
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)   # read-only: can't change anything
    if refs:
        placeholders = ", ".join("?" for _ in refs)
        rows = db.execute(BOOKING_SQL + f" WHERE b.booking_ref IN ({placeholders})", refs).fetchall()
    else:
        rows = db.execute(SAMPLE_SQL).fetchall()
    db.close()

    table = Table(show_lines=True)
    for column in ["Reference", "Driver email", "Status", "Type", "Space", "Start", "End / billing", "Total", "Refunds"]:
        table.add_column(column)
    for ref, email, status, kind, title, start, end, billing, total, refunds in rows:
        table.add_row(ref, email, status, kind, title, start.replace("T", " ")[:16],
                      (end or f"bills {billing}").replace("T", " ")[:16], f"£{total:.2f}", refunds or "-")
    Console().print(table)


if __name__ == "__main__":
    show_bookings(sys.argv[1:])
