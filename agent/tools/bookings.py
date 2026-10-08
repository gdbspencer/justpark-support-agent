"""Booking tools. Today: lookup_booking (read-only)."""

from agent import db

# One message for "no such booking" AND "wrong email", so nobody can use the
# agent to find out whether a booking reference exists.
NOT_FOUND = "No booking found for that reference and email."

BOOKING_SQL = """
    SELECT b.booking_ref, b.booking_type, b.status, b.start_at, b.end_at, b.next_billing_date,
           b.price_gbp, b.fee_gbp, b.total_gbp,
           s.title, s.space_type, s.city, s.postcode_district, s.access_type,
           s.access_instructions, s.opening_hours, s.has_ev_charger,
           v.registration
    FROM bookings b
    JOIN drivers d USING (driver_id)
    JOIN spaces s USING (space_id)
    JOIN vehicles v USING (vehicle_id)
    WHERE b.booking_ref = ?
      AND d.email = ? COLLATE NOCASE      -- the reference AND the email must match
"""

REFUNDS_SQL = """
    SELECT kind, status, COUNT(*) AS count, ROUND(SUM(amount_gbp), 2) AS total_gbp
    FROM refunds WHERE booking_ref = ?
    GROUP BY kind, status ORDER BY kind, status
"""


def lookup_booking(booking_ref: str, email: str) -> dict:
    """Return one booking's details, or {"error": ...} if the reference and email don't match."""
    if not booking_ref or not email or not booking_ref.strip() or not email.strip():
        return {"error": "Please provide both the booking reference and the email used to book."}

    # Be forgiving about how people type: " jpb-4821937 " and "Ruth@Example.com " both work.
    ref = booking_ref.strip().upper()
    row = db.fetch_one(BOOKING_SQL, (ref, email.strip()))
    if row is None:
        return {"error": NOT_FOUND}

    is_monthly = row["booking_type"] == "monthly"
    return {
        "booking_ref": row["booking_ref"],
        "booking_type": row["booking_type"],
        "status": row["status"],
        "start_at": row["start_at"],
        # Rolling monthly bookings have no end, just a next billing date.
        "end_at": row["end_at"],
        "next_billing_date": row["next_billing_date"] if is_monthly else None,
        "vehicle_registration": row["registration"],
        "space": {
            "title": row["title"],
            "space_type": row["space_type"],
            "city": row["city"],
            "postcode_district": row["postcode_district"],
            "access_type": row["access_type"],
            "access_instructions": row["access_instructions"],
            "opening_hours": row["opening_hours"],
            "has_ev_charger": bool(row["has_ev_charger"]),
        },
        "price_gbp": row["price_gbp"],
        "fee_gbp": row["fee_gbp"],
        "total_gbp": row["total_gbp"],
        "refunds": db.fetch_all(REFUNDS_SQL, (row["booking_ref"],)),
    }


LOOKUP_BOOKING_TOOL = {
    "name": "lookup_booking",
    "description": (
        "Look up one of the driver's bookings. Use this whenever the driver asks about a booking "
        "they already have: where the space is, when it starts or ends, how to get in, the vehicle "
        "on it, what they paid, or refunds so far. "
        "Needs BOTH the booking reference (for example JPB-4821937) AND the email address the driver "
        "used to book. Ask the driver for whichever is missing; never guess or reuse one from another "
        "booking. "
        "Returns the booking type and status, start and end times (or the next billing date for a "
        "monthly booking), the space's name, type, city, postcode district, access type, access "
        "instructions, opening hours and whether it has EV charging, the vehicle registration, the "
        "price, fee and total in pounds, and any refunds grouped by kind and status. Times are UK "
        "local time. "
        "If the reference and email don't match a booking, it returns an error saying no booking was "
        "found. It doesn't say which detail was wrong, and you shouldn't guess."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "booking_ref": {
                "type": "string",
                "description": "The booking reference exactly as the driver gave it, e.g. JPB-4821937.",
            },
            "email": {
                "type": "string",
                "description": "The email address the driver says they booked with.",
            },
        },
        "required": ["booking_ref", "email"],
        "additionalProperties": False,
    },
    "strict": True,   # the API guarantees the input matches this schema exactly
}
