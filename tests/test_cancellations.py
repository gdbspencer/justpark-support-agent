"""cancel_booking: the 24-hour policy (fee included), monthly bookings, and nothing written without a yes."""

from datetime import datetime, timedelta

from agent import config, db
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


# A monthly booking that hasn't started gets the first month back in full, whatever the
# timing: the 24-hour rule doesn't apply (George's choice, 28 October: simple and generous).

def lead_time(ref):
    return datetime.fromisoformat(booking(ref)["start_at"]) - config.NOW


def add_monthly_starting_in(hours):
    """A test-only upcoming monthly booking, added to this test's private database copy.
    (The seed has none starting within 24 hours, and changing the seed would change the data.)"""
    ref = "JPB-0000024"
    start = config.NOW + timedelta(hours=hours)
    with db.transaction() as connection:
        connection.execute(
            "INSERT INTO bookings (booking_ref, driver_id, space_id, vehicle_id, booking_type, start_at, "
            "end_at, next_billing_date, status, price_gbp, fee_gbp, total_gbp, created_at) "
            "VALUES (?, 'D0001', 'S0006', 'V0001', 'monthly', ?, NULL, ?, 'upcoming', 175.00, 4.99, 179.99, ?)",
            (ref, start.isoformat(timespec="seconds"), "2026-11-05", "2026-10-04T09:00:00"))
    return ref


def assert_cancelled_with_a_full_first_month_refund(ref, result, total):
    after = booking(ref)
    assert result["refund_gbp"] == total
    # Never started, so no end date to record (the seed's cancelled monthlies all did start), and no more billing.
    assert (after["status"], after["end_at"], after["next_billing_date"]) == ("cancelled", None, None)
    # A policy refund: issued straight away, even though it's over £40.
    assert total > 40 and refunds(ref) == [{"kind": "cancellation", "status": "issued", "amount_gbp": total}]


def test_monthly_starting_more_than_24_hours_away_gets_the_first_month_back(fresh_db, email_for):
    ref = db.fetch_one("SELECT booking_ref FROM bookings WHERE booking_type = 'monthly' "
                       "AND status = 'upcoming' ORDER BY booking_ref")["booking_ref"]
    total = booking(ref)["total_gbp"]
    assert lead_time(ref) > timedelta(hours=24)

    result = cancel_booking(ref, email_for(ref), customer_confirmed=True)

    assert_cancelled_with_a_full_first_month_refund(ref, result, total)


def test_monthly_starting_less_than_24_hours_away_still_gets_the_first_month_back(fresh_db, email_for):
    ref = add_monthly_starting_in(hours=8)
    assert lead_time(ref) < timedelta(hours=24)

    result = cancel_booking(ref, email_for("JPB-4821937"), customer_confirmed=True)   # D0001's email

    assert_cancelled_with_a_full_first_month_refund(ref, result, 179.99)              # not 50%


def test_cancelling_a_monthly_that_hasnt_started_needs_a_clear_yes(fresh_db, email_for):
    ref = add_monthly_starting_in(hours=8)
    preview = cancel_booking(ref, email_for("JPB-4821937"), customer_confirmed=False)
    assert preview["needs_confirmation"] is True and "£179.99" in preview["summary"]
    assert booking(ref)["status"] == "upcoming" and refunds(ref) == []


def test_wrong_email_gets_the_generic_message_and_nothing_changes(fresh_db):
    assert cancel_booking(THREE_DAYS, "someone.else@example.com", customer_confirmed=True) == {"error": NOT_FOUND}
    assert booking(THREE_DAYS)["status"] == "upcoming" and refunds(THREE_DAYS) == []
