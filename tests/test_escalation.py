"""escalate_to_human: a useful ticket, only the allowed values, and no way to probe for bookings."""

from agent import db
from agent.tools.escalation import SUMMARY_LIMIT, escalate_to_human

LOCKED_IN = "JPB-6618205"   # test booking 10: the car park that closes at midnight


def escalations():
    return db.fetch_all("SELECT * FROM escalations ORDER BY escalation_id")


def test_a_ticket_is_created_and_linked_to_the_booking(fresh_db, email_for):
    summary = ("Driver on booking JPB-6618205 (Southwark Street car park) says the shutters are down and "
               "she can't get her car out. Alone, feels unsafe. Advised 999 if in danger. Wants to get out.")

    result = escalate_to_human("safety", "urgent", summary, LOCKED_IN, email_for(LOCKED_IN))

    (row,) = escalations()
    driver_id = db.fetch_one("SELECT driver_id FROM bookings WHERE booking_ref = ?", (LOCKED_IN,))["driver_id"]
    assert result["ticket"] == f"ESC-{row['escalation_id']}"
    assert result["expected_response"] == "within 15 minutes"
    assert (row["category"], row["urgency"], row["summary"], row["booking_ref"], row["driver_id"]) == \
        ("safety", "urgent", summary, LOCKED_IN, driver_id)


def test_unknown_category_or_urgency_is_rejected(fresh_db):
    assert "Use one of" in escalate_to_human("vip", "urgent", "Help.")["error"]
    assert "Use one of" in escalate_to_human("safety", "asap", "Help.")["error"]
    assert escalations() == []


def test_a_summary_over_600_characters_is_rejected_not_cut_short(fresh_db):
    result = escalate_to_human("other", "normal", "x" * (SUMMARY_LIMIT + 1))
    assert "601 characters" in result["error"] and escalations() == []
    assert "ticket" in escalate_to_human("other", "normal", "x" * SUMMARY_LIMIT)    # exactly 600 is fine


def test_a_wrong_email_still_creates_a_ticket_and_reveals_nothing(fresh_db, email_for):
    matched = escalate_to_human("complaint", "normal", "Unhappy driver.", LOCKED_IN, email_for(LOCKED_IN))
    unmatched = escalate_to_human("complaint", "normal", "Unhappy driver.", LOCKED_IN, "someone.else@example.com")

    linked, unlinked = escalations()
    assert linked["booking_ref"] == LOCKED_IN
    assert (unlinked["booking_ref"], unlinked["driver_id"]) == (None, None)
    # The two replies differ only in the ticket number, so the model learns nothing about the booking.
    same_shape = lambda reply: reply["message"].replace(reply["ticket"], "ESC-?")
    assert same_shape(matched) == same_shape(unmatched)
    assert {k: v for k, v in matched.items() if k not in ("ticket", "message")} == \
        {k: v for k, v in unmatched.items() if k not in ("ticket", "message")}


def test_no_booking_given_is_fine(fresh_db):
    result = escalate_to_human("space_owner", "normal", "Owner asking about a missing payout.")
    (row,) = escalations()
    assert result["ticket"] == f"ESC-{row['escalation_id']}" and row["booking_ref"] is None
