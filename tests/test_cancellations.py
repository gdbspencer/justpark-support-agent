"""cancel_booking: the 24-hour policy (fee included), monthly bookings, and nothing written without a yes."""

from agent import db
from agent.tools.bookings import NOT_FOUND, cancel_booking

THREE_DAYS = "JPB-4821937"   # test booking 1: starts in 3 days, £18.00
TWO_HOURS = "JPB-5530214"    # test booking 2: starts in 2 hours, £20.00
ACTIVE = "JPB-6104478"       # test booking 3: active reservation
COMPLETED = "JPB-7265391"    # test booking 5: completed
MONTHLY = "JPB-8173625"      # test booking 7: active monthly, next billing 2026-10-18
CANCELLED = "JPB-1496830"    # test booking 8: already cancelled and refunded


def booking(ref):
    return db.fetch_one("SELECT * FROM bookings WHERE booking_ref = ?", (ref,))


def refunds(ref):
    return db.fetch_all("SELECT kind, status, amount_gbp FROM refunds WHERE booking_ref = ? "
                        "ORDER BY refund_id", (ref,))


def test_three_days_ahead_gets_a_full_refund_including_the_fee(fresh_db, email_for):
    before = booking(THREE_DAYS)
    assert before["total_gbp"] == round(before["price_gbp"] + before["fee_gbp"], 2) == 18.00

    result = cancel_booking(THREE_DAYS, email_for(THREE_DAYS), customer_confirmed=True)

    assert result["refund_gbp"] == before["total_gbp"] == 18.00      # the fee comes back too
    assert booking(THREE_DAYS)["status"] == "cancelled"
    assert refunds(THREE_DAYS) == [{"kind": "cancellation", "status": "issued", "amount_gbp": 18.00}]


def test_two_hours_ahead_gets_half_the_total_including_the_fee(fresh_db, email_for):
    preview = cancel_booking(TWO_HOURS, email_for(TWO_HOURS), customer_confirmed=False)
    assert "£10.00" in preview["summary"] and "less than 24 hours" in preview["summary"]

    result = cancel_booking(TWO_HOURS, email_for(TWO_HOURS), customer_confirmed=True)

    assert result["refund_gbp"] == 10.00                  # 50% of £20.00 (£18.00 + £2.00 fee)
    assert refunds(TWO_HOURS) == [{"kind": "cancellation", "status": "issued", "amount_gbp": 10.00}]


def test_without_a_clear_yes_nothing_is_written(fresh_db, email_for):
    for confirmed in (False, "true", None):              # only the boolean True counts as a yes
        result = cancel_booking(THREE_DAYS, email_for(THREE_DAYS), customer_confirmed=confirmed)
        assert result["needs_confirmation"] is True and "£18.00" in result["summary"]
    assert booking(THREE_DAYS)["status"] == "upcoming"
    assert refunds(THREE_DAYS) == []


def test_started_finished_and_cancelled_bookings_are_refused(fresh_db, email_for):
    for ref, reason in ((ACTIVE, "started"), (COMPLETED, "finished"), (CANCELLED, "already been cancelled")):
        before = (booking(ref), refunds(ref))
        result = cancel_booking(ref, email_for(ref), customer_confirmed=True)
        assert reason in result["error"]
        assert (booking(ref), refunds(ref)) == before      # nothing written


def test_active_monthly_ends_at_the_next_billing_date_with_no_refund(fresh_db, email_for):
    result = cancel_booking(MONTHLY, email_for(MONTHLY), customer_confirmed=True)

    after = booking(MONTHLY)
    assert result["ends_on"] == "2026-10-18" and result["refund_gbp"] == 0
    # stored exactly like the seed's cancelled monthly bookings
    assert (after["status"], after["end_at"], after["next_billing_date"]) == \
        ("cancelled", "2026-10-18T00:00:00", None)
    assert refunds(MONTHLY) == []


def test_monthly_that_hasnt_started_is_cancelled_with_the_first_month_refunded(fresh_db, email_for):
    ref = db.fetch_one("SELECT booking_ref FROM bookings WHERE booking_type = 'monthly' "
                       "AND status = 'upcoming' ORDER BY booking_ref")["booking_ref"]
    total = booking(ref)["total_gbp"]

    result = cancel_booking(ref, email_for(ref), customer_confirmed=True)

    after = booking(ref)
    assert result["refund_gbp"] == total
    assert (after["status"], after["next_billing_date"]) == ("cancelled", None)
    # a policy refund: issued straight away even though it's over £40
    assert total > 40 and refunds(ref) == [{"kind": "cancellation", "status": "issued", "amount_gbp": total}]


def test_wrong_email_gets_the_generic_message_and_nothing_changes(fresh_db):
    assert cancel_booking(THREE_DAYS, "someone.else@example.com", customer_confirmed=True) == {"error": NOT_FOUND}
    assert booking(THREE_DAYS)["status"] == "upcoming" and refunds(THREE_DAYS) == []
