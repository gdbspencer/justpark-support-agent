"""Booking tools: look up, cancel, and change the number plate on a booking.

Also home to the pieces every booking tool shares: the reference-and-email check
(find_booking), writing a refund row, and turning dates and money into words.
"""

import re
from datetime import datetime, timedelta

from agent import config, db
from agent.policy import cancellation_fraction

# One message for "no such booking" AND "wrong email", so nobody can use the
# agent to find out whether a booking reference exists.
NOT_FOUND = "No booking found for that reference and email."
MISSING_DETAILS = "Please provide both the booking reference and the email used to book."
REFUND_TIMING = "Refunds go back to the original payment method within up to 10 working days."

BOOKING_SQL = """
    SELECT b.booking_ref, b.driver_id, b.vehicle_id, b.booking_type, b.status,
           b.start_at, b.end_at, b.next_billing_date, b.price_gbp, b.fee_gbp, b.total_gbp,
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

INSERT_REFUND_SQL = """
    INSERT INTO refunds (booking_ref, amount_gbp, kind, status, reason, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
"""


# --------------------------------------------------------------------------
# Shared pieces
# --------------------------------------------------------------------------

def find_booking(booking_ref, email, connection=None):
    """The check every booking tool shares: the reference AND the email must match.

    Returns (booking, None) if they do, or (None, error), where error is the tool
    result to send back. Pass `connection` to run the check inside a write transaction.
    """
    if not (booking_ref or "").strip() or not (email or "").strip():
        return None, {"error": MISSING_DETAILS}
    # Be forgiving about how people type: " jpb-4821937 " and "Ruth@Example.com " both work.
    params = (booking_ref.strip().upper(), email.strip())
    if connection is None:
        booking = db.fetch_one(BOOKING_SQL, params)
    else:
        row = connection.execute(BOOKING_SQL, params).fetchone()
        booking = dict(row) if row else None
    if booking is None:
        return None, {"error": NOT_FOUND}
    return booking, None


def needs_confirmation(summary):
    """Nothing has changed yet. The agent reads this to the driver and waits for a clear yes."""
    return {"needs_confirmation": True, "summary": summary}


def add_refund(connection, booking_ref, amount, kind, status, reason):
    """Write one refund row (inside the caller's transaction). Returns its refund ID."""
    cursor = connection.execute(
        INSERT_REFUND_SQL, (booking_ref, amount, kind, status, reason, now_text()))
    return cursor.lastrowid


def now_text():
    """The fixed 'now', in the same format as the database's other times."""
    return config.NOW.isoformat(timespec="seconds")


def pounds(amount):
    return f"£{amount:,.2f}"


def when(iso_text):
    """'2026-10-08T10:00:00' -> 'Thursday 8 October 2026, 10:00'"""
    moment = datetime.fromisoformat(iso_text)
    return f"{moment:%A} {moment.day} {moment:%B %Y, %H:%M}"


def day(iso_text):
    """'2026-10-18' -> 'Sunday 18 October 2026'"""
    moment = datetime.fromisoformat(iso_text)
    return f"{moment:%A} {moment.day} {moment:%B %Y}"


def period(start_text, end_text):
    """'Thursday 8 October 2026, 10:00 to 17:00', or two full dates if it runs over several days."""
    start, end = datetime.fromisoformat(start_text), datetime.fromisoformat(end_text)
    if start.date() == end.date():
        return f"{when(start_text)} to {end:%H:%M}"
    return f"{when(start_text)} to {when(end_text)}"


def how_long(gap):
    """A time gap in words: '3 days', '2 hours', '45 minutes'."""
    hours = gap.total_seconds() / 3600
    if hours >= 48:
        return f"{gap.days} days"
    if hours >= 1:
        return f"{int(hours)} hour{'s' if int(hours) != 1 else ''}"
    return f"{int(gap.total_seconds() // 60)} minutes"


# Input fields several tools share, described once.
BOOKING_REF_FIELD = {
    "type": "string",
    "description": "The booking reference exactly as the driver gave it, e.g. JPB-4821937.",
}
EMAIL_FIELD = {
    "type": "string",
    "description": "The email address the driver says they booked with.",
}
CONFIRMED_FIELD = {
    "type": "boolean",
    "description": "true only after the driver has clearly said yes to the summary from an "
                   "earlier call to this tool. Otherwise false.",
}


# --------------------------------------------------------------------------
# lookup_booking (read-only)
# --------------------------------------------------------------------------

def lookup_booking(booking_ref: str, email: str) -> dict:
    """Return one booking's details, or {"error": ...} if the reference and email don't match."""
    booking, error = find_booking(booking_ref, email)
    if error:
        return error

    is_monthly = booking["booking_type"] == "monthly"
    return {
        "booking_ref": booking["booking_ref"],
        "booking_type": booking["booking_type"],
        "status": booking["status"],
        "start_at": booking["start_at"],
        # Rolling monthly bookings have no end, just a next billing date.
        "end_at": booking["end_at"],
        "next_billing_date": booking["next_billing_date"] if is_monthly else None,
        "vehicle_registration": booking["registration"],
        "space": {
            "title": booking["title"],
            "space_type": booking["space_type"],
            "city": booking["city"],
            "postcode_district": booking["postcode_district"],
            "access_type": booking["access_type"],
            "access_instructions": booking["access_instructions"],
            "opening_hours": booking["opening_hours"],
            "has_ev_charger": bool(booking["has_ev_charger"]),
        },
        "price_gbp": booking["price_gbp"],
        "fee_gbp": booking["fee_gbp"],
        "total_gbp": booking["total_gbp"],
        "refunds": db.fetch_all(REFUNDS_SQL, (booking["booking_ref"],)),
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
        "properties": {"booking_ref": BOOKING_REF_FIELD, "email": EMAIL_FIELD},
        "required": ["booking_ref", "email"],
        "additionalProperties": False,
    },
    "strict": True,   # the API guarantees the input matches this schema exactly
}


# --------------------------------------------------------------------------
# cancel_booking
# --------------------------------------------------------------------------

def cancel_booking(booking_ref: str, email: str, customer_confirmed: bool) -> dict:
    """Cancel a booking under the cancellation policy. Writes nothing unless customer_confirmed is True."""
    with db.transaction() as connection:
        booking, error = find_booking(booking_ref, email, connection)
        if error:
            return error
        if booking["booking_type"] == "monthly":
            return cancel_monthly(connection, booking, customer_confirmed)
        return cancel_reservation(connection, booking, customer_confirmed)


def cancel_reservation(connection, booking, customer_confirmed):
    """Hourly or daily booking: 100% or 50% back, by how far ahead it's cancelled."""
    ref, total = booking["booking_ref"], booking["total_gbp"]
    if booking["status"] == "cancelled":
        return {"error": "This booking has already been cancelled."}
    if booking["status"] == "completed":
        return {"error": "This booking has already finished, so it can't be cancelled."}
    lead = datetime.fromisoformat(booking["start_at"]) - config.NOW
    if booking["status"] == "active" or lead <= timedelta(0):
        return {"error": f"This booking started on {when(booking['start_at'])}, so it can't be cancelled."}

    # The shared policy decides; total_gbp already includes the booking fee.
    fraction = cancellation_fraction(lead)
    refund = round(total * fraction, 2)
    hours = config.FREE_CANCELLATION_HOURS
    if fraction == 1.0:
        terms = (f"It starts in {how_long(lead)}, which is {hours} hours or more away, so the "
                 f"refund is the full {pounds(refund)}, booking fee included.")
    else:
        terms = (f"It starts in {how_long(lead)}, which is less than {hours} hours away, so the "
                 f"refund is 50% of the {pounds(total)} paid, booking fee included: {pounds(refund)}.")

    if customer_confirmed is not True:
        return needs_confirmation(
            f"Cancel booking {ref} at {booking['title']}, "
            f"{period(booking['start_at'], booking['end_at'])}. {terms} {REFUND_TIMING}")

    connection.execute("UPDATE bookings SET status = 'cancelled' WHERE booking_ref = ?", (ref,))
    # Policy refunds are issued straight away: no £40 approval gate (see issue_refund).
    add_refund(connection, ref, refund, "cancellation", "issued",
               f"Cancelled by the driver {how_long(lead)} before the start: "
               f"{int(fraction * 100)}% refund under the cancellation policy")
    return {"cancelled": True, "booking_ref": ref, "refund_gbp": refund, "refund_status": "issued",
            "message": f"Booking {ref} is cancelled, and {pounds(refund)} is on its way back. {REFUND_TIMING}"}


def cancel_monthly(connection, booking, customer_confirmed):
    """Monthly booking: an active one ends at its next billing date with no refund.
    One that hasn't started yet is cancelled now, with the first month refunded in full,
    whatever the timing: the 24-hour rule doesn't apply (George's choice, 28 Oct: simple and generous)."""
    ref = booking["booking_ref"]
    if booking["status"] == "cancelled":
        ends = f" It ends on {day(booking['end_at'])}." if booking["end_at"] else ""
        return {"error": f"This monthly booking has already been cancelled.{ends}"}
    if booking["status"] == "completed":
        return {"error": "This monthly booking has already ended, so it can't be cancelled."}

    if booking["status"] == "upcoming":
        refund = booking["total_gbp"]
        if customer_confirmed is not True:
            return needs_confirmation(
                f"Cancel monthly booking {ref} at {booking['title']}, which hasn't started yet "
                f"(it starts on {day(booking['start_at'])}). It will be cancelled straight away and "
                f"the first month refunded in full: {pounds(refund)}, booking fee included. {REFUND_TIMING}")
        # It never ran, so there's no end date to record; just no more billing.
        connection.execute("UPDATE bookings SET status = 'cancelled', next_billing_date = NULL "
                           "WHERE booking_ref = ?", (ref,))
        add_refund(connection, ref, refund, "cancellation", "issued",
                   "Monthly booking cancelled before it started: first month refunded in full")
        return {"cancelled": True, "booking_ref": ref, "refund_gbp": refund, "refund_status": "issued",
                "message": f"Monthly booking {ref} is cancelled, and {pounds(refund)} is on its way back. "
                           f"{REFUND_TIMING}"}

    # Active: it runs until the next billing date, then stops. Stored the way the seed stores it.
    ends_on = booking["next_billing_date"]
    if customer_confirmed is not True:
        return needs_confirmation(
            f"Cancel monthly booking {ref} at {booking['title']}. It will end on {day(ends_on)}, "
            f"its next billing date: the driver can keep parking until then and won't be charged "
            f"again. There's no refund for the rest of the current month.")
    connection.execute("UPDATE bookings SET status = 'cancelled', end_at = ?, next_billing_date = NULL "
                       "WHERE booking_ref = ?", (f"{ends_on}T00:00:00", ref))
    return {"cancelled": True, "booking_ref": ref, "ends_on": ends_on, "refund_gbp": 0,
            "message": f"Monthly booking {ref} is cancelled. It ends on {day(ends_on)}, "
                       f"and there won't be any more charges."}


CANCEL_BOOKING_TOOL = {
    "name": "cancel_booking",
    "description": (
        "Cancel one of the driver's bookings under the cancellation policy. Use this when the driver "
        "asks to cancel a booking. "
        "Needs the booking reference, the email used to book, and customer_confirmed. Always call it "
        "first with customer_confirmed false: nothing changes, and it returns a summary of exactly "
        "what would happen, including the exact refund. Tell the driver that summary and ask whether "
        "to go ahead. Only call it again with customer_confirmed true after a clear yes. "
        "The tool applies the policy itself, so don't work out amounts yourself: a reservation "
        "cancelled 24 hours or more before it starts is refunded in full, less than 24 hours before "
        "gets 50%, and one that has started can't be cancelled. An active monthly booking ends at its "
        "next billing date with no refund; a monthly booking that hasn't started yet can be cancelled "
        "at any time before it starts, with the first month refunded in full. "
        "Returns what was done and the refund, or an error explaining why it can't be cancelled, "
        "which you can pass on to the driver."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "booking_ref": BOOKING_REF_FIELD,
            "email": EMAIL_FIELD,
            "customer_confirmed": CONFIRMED_FIELD,
        },
        "required": ["booking_ref", "email", "customer_confirmed"],
        "additionalProperties": False,
    },
    "strict": True,
}


# --------------------------------------------------------------------------
# update_vehicle
# --------------------------------------------------------------------------

# Current-style UK plates only: two letters, two numbers, three letters (AB12 CDE).
# Older formats, personalised and foreign plates don't fit, so a colleague handles those.
CURRENT_UK_PLATE = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z]{3}")
ANPR_NOTE = "At car parks with number plate cameras, the new plate applies to this booking only."


def tidy_plate(text):
    """' kh20bhu' -> 'KH20 BHU'. Returns None if it isn't a current-style UK plate."""
    compact = re.sub(r"\s+", "", (text or "").upper())
    if not CURRENT_UK_PLATE.fullmatch(compact):
        return None
    return f"{compact[:4]} {compact[4:]}"


def vehicle_for(connection, driver_id, plate):
    """The driver's saved vehicle with this plate, or a new one added to their account."""
    row = connection.execute("SELECT vehicle_id FROM vehicles WHERE driver_id = ? AND registration = ?",
                             (driver_id, plate)).fetchone()
    if row:
        return row["vehicle_id"]
    highest = connection.execute(
        "SELECT MAX(CAST(SUBSTR(vehicle_id, 2) AS INTEGER)) AS n FROM vehicles").fetchone()["n"]
    vehicle_id = f"V{highest + 1:04d}"
    connection.execute("INSERT INTO vehicles (vehicle_id, driver_id, registration) VALUES (?, ?, ?)",
                       (vehicle_id, driver_id, plate))
    return vehicle_id


def update_vehicle(booking_ref: str, email: str, new_registration: str, customer_confirmed: bool) -> dict:
    """Change the number plate on an upcoming or active booking. Writes nothing without a clear yes."""
    plate = tidy_plate(new_registration)
    if plate is None:
        return {"error": f"'{new_registration}' doesn't look like a current UK number plate (two letters, "
                         f"two numbers, then three letters, like AB12 CDE). Older, personalised and foreign "
                         f"plates can't be changed here, so a colleague would need to help."}

    with db.transaction() as connection:
        booking, error = find_booking(booking_ref, email, connection)
        if error:
            return error
        ref, old = booking["booking_ref"], booking["registration"]
        if booking["status"] == "completed":
            return {"error": "This booking has already finished, so its number plate can't be changed."}
        if booking["status"] == "cancelled":
            return {"error": "This booking was cancelled, so its number plate can't be changed."}
        if plate == old:
            return {"changed": False, "message": f"{plate} is already the number plate on booking {ref}."}
        if customer_confirmed is not True:
            return needs_confirmation(f"Change the number plate on booking {ref} from {old} to {plate}. "
                                      f"{ANPR_NOTE}")
        vehicle_id = vehicle_for(connection, booking["driver_id"], plate)
        connection.execute("UPDATE bookings SET vehicle_id = ? WHERE booking_ref = ?", (vehicle_id, ref))
        return {"changed": True, "booking_ref": ref, "old_registration": old, "new_registration": plate,
                "message": f"The number plate on booking {ref} is now {plate}. {ANPR_NOTE}"}


UPDATE_VEHICLE_TOOL = {
    "name": "update_vehicle",
    "description": (
        "Change the number plate on one of the driver's bookings. Use this when the driver says the plate "
        "on a booking is wrong, or they'll be parking a different vehicle. Works only on upcoming or "
        "active bookings, including monthly ones. "
        "Needs the booking reference, the email used to book, the new registration and "
        "customer_confirmed. Accepts current-style UK plates such as AB12 CDE; older, personalised and "
        "foreign plates need a colleague. Always call it first with customer_confirmed false: nothing "
        "changes, and it returns a summary of the change. Tell the driver, and only call it again with "
        "customer_confirmed true after a clear yes. "
        "Returns the old and new plate, or an error explaining why it can't be changed, which you can "
        "pass on to the driver."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "booking_ref": BOOKING_REF_FIELD,
            "email": EMAIL_FIELD,
            "new_registration": {"type": "string",
                                 "description": "The new number plate as the driver typed it, e.g. AB12 CDE."},
            "customer_confirmed": CONFIRMED_FIELD,
        },
        "required": ["booking_ref", "email", "new_registration", "customer_confirmed"],
        "additionalProperties": False,
    },
    "strict": True,
}
