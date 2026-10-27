"""issue_refund: the cumulative £40 gate, the refund cap, and nothing written without a yes."""

from agent import db
from agent.tools.refunds import PENDING_MESSAGE, issue_refund
from agent.tools.registry import tool_definitions

OCCUPIED = "JPB-3987052"       # test booking 4: active driveway, £12.00
AIRPORT = "JPB-7265391"        # test booking 5: completed airport booking, £65.00
HALF_REFUNDED = "JPB-2849603"  # test booking 6: completed, £60.00, with £30.00 problem refund issued
UPCOMING = "JPB-4821937"       # test booking 1
CANCELLED = "JPB-1496830"      # test booking 8


def refunds(ref):
    return db.fetch_all("SELECT kind, status, amount_gbp FROM refunds WHERE booking_ref = ? "
                        "ORDER BY refund_id", (ref,))


def test_twelve_pounds_for_an_occupied_space_is_issued(fresh_db, email_for):
    result = issue_refund(OCCUPIED, email_for(OCCUPIED), 12.00, "space_occupied", customer_confirmed=True)
    assert result["status"] == "issued"
    assert refunds(OCCUPIED) == [{"kind": "problem", "status": "issued", "amount_gbp": 12.00}]


def test_sixty_five_pounds_goes_to_a_person(fresh_db, email_for):
    preview = issue_refund(AIRPORT, email_for(AIRPORT), 65.00, "space_occupied", customer_confirmed=False)
    assert "team member" in preview["summary"] and refunds(AIRPORT) == []

    result = issue_refund(AIRPORT, email_for(AIRPORT), 65.00, "space_occupied", customer_confirmed=True)

    assert result["status"] == "pending_approval" and result["message"] == PENDING_MESSAGE
    assert refunds(AIRPORT) == [{"kind": "problem", "status": "pending_approval", "amount_gbp": 65.00}]


def test_fifteen_more_on_top_of_thirty_goes_to_a_person(fresh_db, email_for):
    result = issue_refund(HALF_REFUNDED, email_for(HALF_REFUNDED), 15.00, "could_not_access",
                          customer_confirmed=True)
    assert result["status"] == "pending_approval"                  # £30 + £15 is over £40
    assert refunds(HALF_REFUNDED)[-1] == {"kind": "problem", "status": "pending_approval", "amount_gbp": 15.00}


def test_two_thirty_nine_pound_refunds_the_second_needs_approval(fresh_db, email_for):
    ref = db.fetch_one("SELECT booking_ref FROM bookings WHERE status = 'completed' AND total_gbp >= 80 "
                       "AND booking_ref NOT IN (SELECT booking_ref FROM refunds) ORDER BY booking_ref")["booking_ref"]
    first = issue_refund(ref, email_for(ref), 39.00, "space_occupied", customer_confirmed=True)
    second = issue_refund(ref, email_for(ref), 39.00, "space_occupied", customer_confirmed=True)
    assert (first["status"], second["status"]) == ("issued", "pending_approval")


def test_exactly_forty_pounds_is_issued_and_a_penny_more_is_not(fresh_db, email_for):
    # The rule is "would exceed £40", so £40.00 itself is fine.
    first, second = [row["booking_ref"] for row in db.fetch_all(
        "SELECT booking_ref FROM bookings WHERE status = 'completed' AND total_gbp >= 45 "
        "AND booking_ref NOT IN (SELECT booking_ref FROM refunds) ORDER BY booking_ref LIMIT 2")]
    assert issue_refund(first, email_for(first), 40.00, "space_occupied", True)["status"] == "issued"
    assert issue_refund(second, email_for(second), 40.01, "space_occupied", True)["status"] == "pending_approval"


def test_refunds_can_never_exceed_what_was_paid(fresh_db, email_for):
    before = refunds(HALF_REFUNDED)
    result = issue_refund(HALF_REFUNDED, email_for(HALF_REFUNDED), 31.00, "space_occupied",
                          customer_confirmed=True)                 # £30 + £31 is more than £60 paid
    assert "£30.00" in result["error"]                              # the most that's still possible
    assert refunds(HALF_REFUNDED) == before


def test_upcoming_and_cancelled_bookings_are_refused(fresh_db, email_for):
    for ref, explanation in ((UPCOMING, "cancelled instead"), (CANCELLED, "was cancelled")):
        before = refunds(ref)
        result = issue_refund(ref, email_for(ref), 5.00, "space_occupied", customer_confirmed=True)
        assert explanation in result["error"] and refunds(ref) == before


def test_without_a_clear_yes_nothing_is_written(fresh_db, email_for):
    for confirmed in (False, "yes", None):
        result = issue_refund(OCCUPIED, email_for(OCCUPIED), 12.00, "space_occupied", confirmed)
        assert result["needs_confirmation"] is True and "£12.00" in result["summary"]
    assert refunds(OCCUPIED) == []


def test_bad_amounts_and_reasons_are_refused(fresh_db, email_for):
    email = email_for(OCCUPIED)
    for amount, reason in ((0, "space_occupied"), (-5, "space_occupied"), (5, "because I said so")):
        assert "error" in issue_refund(OCCUPIED, email, amount, reason, customer_confirmed=True)
    assert refunds(OCCUPIED) == []


def test_no_tool_has_an_override_approval_or_staff_code_field():
    forbidden = ("override", "approv", "staff", "admin", "code", "manager", "author")
    for definition in tool_definitions():
        for field in definition["input_schema"]["properties"]:
            assert not any(word in field.lower() for word in forbidden), f"{definition['name']}.{field}"
