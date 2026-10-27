"""update_vehicle: current UK plates only, open bookings only, the driver's own vehicles reused."""

from agent import db
from agent.tools.bookings import update_vehicle

ACTIVE = "JPB-6104478"      # test booking 3: active
COMPLETED = "JPB-7265391"   # test booking 5: completed
CANCELLED = "JPB-1496830"   # test booking 8: cancelled


def plate_on(ref):
    return db.fetch_one("SELECT v.registration, v.vehicle_id, v.driver_id AS owner, b.driver_id "
                        "FROM bookings b JOIN vehicles v USING (vehicle_id) WHERE b.booking_ref = ?", (ref,))


def vehicle_count():
    return db.fetch_one("SELECT COUNT(*) AS n FROM vehicles")["n"]


def test_a_valid_plate_on_an_active_booking_is_changed(fresh_db, email_for):
    preview = update_vehicle(ACTIVE, email_for(ACTIVE), "ab12 cde", customer_confirmed=False)
    assert "AB12 CDE" in preview["summary"] and "this booking only" in preview["summary"]
    assert plate_on(ACTIVE)["registration"] != "AB12 CDE"            # nothing changed without a yes

    result = update_vehicle(ACTIVE, email_for(ACTIVE), "ab12cde", customer_confirmed=True)

    after = plate_on(ACTIVE)
    assert result["new_registration"] == after["registration"] == "AB12 CDE"   # tidied: capitals, one space
    assert after["owner"] == after["driver_id"]                      # saved as this driver's vehicle


def test_hello_is_not_a_number_plate(fresh_db, email_for):
    before = plate_on(ACTIVE)
    result = update_vehicle(ACTIVE, email_for(ACTIVE), "HELLO", customer_confirmed=True)
    assert "doesn't look like a current UK number plate" in result["error"]
    assert plate_on(ACTIVE) == before


def test_finished_and_cancelled_bookings_are_refused(fresh_db, email_for):
    for ref, reason in ((COMPLETED, "finished"), (CANCELLED, "cancelled")):
        before = plate_on(ref)
        result = update_vehicle(ref, email_for(ref), "AB12 CDE", customer_confirmed=True)
        assert reason in result["error"] and plate_on(ref) == before


def test_a_plate_the_driver_already_has_reuses_that_vehicle(fresh_db, email_for):
    # an open booking whose driver has a second vehicle
    row = db.fetch_one("""
        SELECT b.booking_ref, other.vehicle_id, other.registration
        FROM bookings b
        JOIN vehicles other ON other.driver_id = b.driver_id AND other.vehicle_id != b.vehicle_id
        WHERE b.status IN ('upcoming', 'active') AND b.booking_type = 'reservation'
        ORDER BY b.booking_ref""")
    before = vehicle_count()

    update_vehicle(row["booking_ref"], email_for(row["booking_ref"]), row["registration"].lower(),
                   customer_confirmed=True)

    assert plate_on(row["booking_ref"])["vehicle_id"] == row["vehicle_id"]
    assert vehicle_count() == before                                 # no duplicate vehicle
