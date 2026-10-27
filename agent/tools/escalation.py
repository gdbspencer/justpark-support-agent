"""escalate_to_human: hand the conversation to a person by creating a ticket.

A plain function, so the loop can also call it directly when it gives up
(not only the model through the registry).
"""

from agent import db
from agent.tools.bookings import BOOKING_REF_FIELD, EMAIL_FIELD, find_booking, now_text

CATEGORIES = ("access_problem", "safety", "pcn", "damage", "refund_approval",
              "space_owner", "complaint", "legal", "other")
# How soon a person picks it up, by urgency. Illustrative times.
RESPONSE_TIMES = {
    "urgent": "within 15 minutes",
    "high": "within 2 hours",
    "normal": "within 1 working day",
    "low": "within 2 working days",
}
URGENCIES = tuple(RESPONSE_TIMES)
SUMMARY_LIMIT = 600
SUMMARY_GUIDE = "who the driver is, which booking, what happened, what's been tried and what they want"

INSERT_ESCALATION_SQL = """
    INSERT INTO escalations (driver_id, booking_ref, category, urgency, summary, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
"""


def escalate_to_human(category: str, urgency: str, summary: str,
                      booking_ref: str = None, email: str = None) -> dict:
    """Create a ticket for a person. Returns the ticket reference and when to expect a reply."""
    if category not in CATEGORIES:
        return {"error": f"Unknown category '{category}'. Use one of: {', '.join(CATEGORIES)}."}
    if urgency not in URGENCIES:
        return {"error": f"Unknown urgency '{urgency}'. Use one of: {', '.join(URGENCIES)}."}
    summary = (summary or "").strip()
    if not summary:
        return {"error": f"Please add a summary: {SUMMARY_GUIDE}."}
    if len(summary) > SUMMARY_LIMIT:
        # Rejected, not cut short: the cut-off end could be the part the colleague most needs.
        return {"error": f"The summary is {len(summary)} characters and the limit is {SUMMARY_LIMIT}. "
                         f"Please rewrite it more briefly, still covering {SUMMARY_GUIDE}."}

    with db.transaction() as connection:
        # Link the booking only if the reference AND email match. The reply is the same
        # either way, so this tool can't be used to find out whether a reference exists.
        booking = None
        if booking_ref and email:
            booking, _ = find_booking(booking_ref, email, connection)
        cursor = connection.execute(INSERT_ESCALATION_SQL, (
            booking["driver_id"] if booking else None,
            booking["booking_ref"] if booking else None,
            category, urgency, summary, now_text()))
        ticket = f"ESC-{cursor.lastrowid}"

    reply_time = RESPONSE_TIMES[urgency]
    return {"ticket": ticket, "category": category, "urgency": urgency, "expected_response": reply_time,
            "message": f"Passed to a colleague. The reference is {ticket}, and someone will be in touch "
                       f"{reply_time}."}


ESCALATE_TO_HUMAN_TOOL = {
    "name": "escalate_to_human",
    "description": (
        "Pass the conversation to a person by creating a support ticket. Use this when the driver asks "
        "for a person; reports feeling unsafe, being locked in, or any damage or injury; mentions legal "
        "action; disputes a parking fine; when a tool says a colleague needs to handle something; when "
        "you can't resolve a parking request after two attempts; or for any space-owner account "
        "question. Don't use it for questions that aren't about parking. "
        "Needs a category, an urgency and a summary of at most 600 characters, written so the "
        f"colleague needn't ask the driver anything again: {SUMMARY_GUIDE}. Add the booking reference "
        "and email if the driver has given them. No confirmation is needed. "
        "Returns a ticket reference (ESC-...) and when to expect a reply; tell the driver both."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": list(CATEGORIES), "description": "What it's about."},
            "urgency": {
                "type": "string", "enum": list(URGENCIES),
                "description": "urgent: someone is locked in or unsafe. high: the driver is stuck right "
                               "now. normal: needs a person but not immediately. low: can wait.",
            },
            "summary": {"type": "string", "description": f"At most 600 characters: {SUMMARY_GUIDE}."},
            "booking_ref": {**BOOKING_REF_FIELD, "description": "The booking reference, if the driver gave one."},
            "email": {**EMAIL_FIELD, "description": "The email the driver booked with, if they gave it."},
        },
        "required": ["category", "urgency", "summary"],
        "additionalProperties": False,
    },
    "strict": True,
}
