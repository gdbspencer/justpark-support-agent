"""Checks on the seeded bookings database.

The database is built once into a temporary folder, so these tests never touch
data/store.db.
"""

import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agent.config import NOW
from data.seed import TEST_NOTES_PATH, build_database, render_test_notes, table_hashes

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "store.db"
    build_database(path)
    return path


@pytest.fixture(scope="module")
def db(db_path):
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    yield connection
    connection.close()


def when(text):
    return datetime.fromisoformat(text)


# --------------------------------------------------------------------------
# It builds, and the numbers look right
# --------------------------------------------------------------------------

def test_database_builds_with_every_table(db):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"drivers", "vehicles", "owners", "spaces", "bookings", "refunds", "escalations"} <= tables


def test_no_broken_links_between_tables(db):
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("table, low, high", [
    ("drivers", 190, 210),
    ("vehicles", 200, 300),
    ("owners", 35, 45),
    ("spaces", 115, 125),
    ("bookings", 430, 470),
    ("refunds", 25, 45),
])
def test_row_counts_are_in_range(db, table, low, high):
    (count,) = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    assert low <= count <= high, f"{table} has {count} rows"


def test_booking_mix(db):
    total = db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    share = {r["status"]: r["n"] / total for r in
             db.execute("SELECT status, COUNT(*) AS n FROM bookings GROUP BY status")}
    assert 0.55 <= share["completed"] <= 0.70
    assert 0.15 <= share["upcoming"] <= 0.25
    assert 0.05 <= share["active"] <= 0.12
    assert 0.04 <= share["cancelled"] <= 0.10
    monthly = db.execute("SELECT COUNT(*) FROM bookings WHERE booking_type = 'monthly'").fetchone()[0]
    assert 25 <= monthly <= 35


def test_about_a_fifth_of_reservations_total_over_40_pounds(db):
    over, total = db.execute(
        "SELECT SUM(total_gbp > 40), COUNT(*) FROM bookings WHERE booking_type = 'reservation'").fetchone()
    assert 0.15 <= over / total <= 0.25


def test_places_and_space_types(db):
    cities = {r["city"]: r["n"] for r in db.execute("SELECT city, COUNT(*) AS n FROM spaces GROUP BY city")}
    assert cities["London"] > 0.5 * sum(cities.values())            # mostly London
    assert {"Manchester", "Birmingham", "Bristol", "Leeds", "Edinburgh"} <= set(cities)
    types = {r["space_type"]: r["n"] for r in db.execute("SELECT space_type, COUNT(*) AS n FROM spaces GROUP BY space_type")}
    assert types["airport"] == 4 and types["stadium"] == 6 and types["station"] >= 3


def test_two_problem_refunds_are_waiting_for_approval(db):
    (waiting,) = db.execute(
        "SELECT COUNT(*) FROM refunds WHERE kind = 'problem' AND status = 'pending_approval'").fetchone()
    assert waiting == 2


# --------------------------------------------------------------------------
# Same seed, same data
# --------------------------------------------------------------------------

def test_building_twice_gives_identical_data(db_path, tmp_path):
    second = tmp_path / "second.db"
    build_database(second)
    assert table_hashes(second) == table_hashes(db_path)


def test_data_does_not_depend_on_python_hash_randomisation(db_path):
    """Sets and dicts can reorder between Python runs. If that leaked into the data, this would fail."""
    code = "from data.seed import build_database, table_hashes; import sys; build_database(sys.argv[1]); print(table_hashes(sys.argv[1]))"
    outputs = []
    for hash_seed in ("1", "2"):
        out = subprocess.run(
            [sys.executable, "-c", code, str(db_path.parent / f"hash{hash_seed}.db")],
            cwd=REPO_ROOT, env={**os.environ, "PYTHONHASHSEED": hash_seed},
            capture_output=True, text=True, check=True)
        outputs.append(out.stdout)
    assert outputs[0] == outputs[1] == f"{table_hashes(db_path)}\n"


# --------------------------------------------------------------------------
# The data makes sense
# --------------------------------------------------------------------------

def test_status_matches_the_times(db):
    for b in db.execute("SELECT * FROM bookings"):
        start, end = when(b["start_at"]), when(b["end_at"]) if b["end_at"] else None
        ref = b["booking_ref"]
        if b["status"] == "completed":
            assert end < NOW, ref
        elif b["status"] == "upcoming":
            assert start > NOW, ref
        elif b["status"] == "active":
            assert start <= NOW and (end is None or end > NOW), ref


def test_times_fall_inside_the_window_and_in_order(db):
    for b in db.execute("SELECT * FROM bookings"):
        start = when(b["start_at"])
        assert NOW - timedelta(days=90) <= start <= NOW + timedelta(days=30), b["booking_ref"]
        assert when(b["created_at"]) < start and when(b["created_at"]) <= NOW, b["booking_ref"]
        for moment in (start, when(b["end_at"]) if b["end_at"] else None):
            # 01:00-02:00 on 25 Oct 2026 happens twice, so we avoid it
            assert moment is None or not (datetime(2026, 10, 25, 0) <= moment < datetime(2026, 10, 25, 3))


def test_monthly_bookings_have_the_right_shape(db):
    for b in db.execute("SELECT * FROM bookings WHERE booking_type = 'monthly'"):
        if b["status"] in ("active", "upcoming"):
            assert b["end_at"] is None and b["next_billing_date"], b["booking_ref"]
            assert datetime.fromisoformat(b["next_billing_date"]) > NOW.replace(hour=0, minute=0)
        else:   # cancelled: ends at a billing date and is no longer billed
            assert b["end_at"] and b["next_billing_date"] is None, b["booking_ref"]


def test_no_space_or_vehicle_is_double_booked(db):
    for column in ("space_id", "vehicle_id"):
        by_key = {}
        for b in db.execute("SELECT * FROM bookings WHERE status != 'cancelled' OR booking_type = 'monthly'"):
            end = b["end_at"] or "9999-12-31T00:00:00"
            by_key.setdefault(b[column], []).append((b["start_at"], end, b["booking_ref"]))
        for key, stays in by_key.items():
            stays.sort()
            for (_, end_a, ref_a), (start_b, _, ref_b) in zip(stays, stays[1:]):
                assert end_a <= start_b, f"{ref_a} overlaps {ref_b} on {key}"


def test_bookings_respect_opening_hours(db):
    for b in db.execute("SELECT b.*, s.opening_hours FROM bookings b JOIN spaces s USING (space_id) "
                        "WHERE b.booking_type = 'reservation'"):
        if b["opening_hours"] == "24h":
            continue
        opens, closes = b["opening_hours"].split("-")
        closes = "24:00" if closes == "00:00" else closes
        for moment in (b["start_at"], b["end_at"]):
            time_of_day = moment[11:16] if moment[11:16] != "00:00" else "24:00"
            assert opens <= time_of_day <= closes, f"{b['booking_ref']} {moment} vs {b['opening_hours']}"


def test_refunds_follow_the_policy(db):
    for b in db.execute("SELECT * FROM bookings WHERE booking_type = 'reservation' AND status = 'cancelled'"):
        refunds = db.execute("SELECT * FROM refunds WHERE booking_ref = ? AND kind = 'cancellation'",
                             (b["booking_ref"],)).fetchall()
        assert len(refunds) == 1, b["booking_ref"]
        lead = when(b["start_at"]) - when(refunds[0]["created_at"])
        expected = b["total_gbp"] * (1.0 if lead >= timedelta(hours=24) else 0.5)
        assert refunds[0]["amount_gbp"] == pytest.approx(expected, abs=0.01), b["booking_ref"]
    # monthly cancellations get no refund, and nothing else is cancelled with a cancellation refund
    assert db.execute("SELECT COUNT(*) FROM refunds r JOIN bookings b USING (booking_ref) "
                      "WHERE r.kind = 'cancellation' AND b.status != 'cancelled'").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM refunds r JOIN bookings b USING (booking_ref) "
                      "WHERE b.booking_type = 'monthly'").fetchone()[0] == 0


def test_refunds_never_exceed_what_was_paid(db):
    for row in db.execute("""
            SELECT b.booking_ref, b.total_gbp, SUM(r.amount_gbp) AS refunded
            FROM refunds r JOIN bookings b USING (booking_ref)
            WHERE r.status IN ('issued', 'pending_approval') GROUP BY b.booking_ref"""):
        assert row["refunded"] <= row["total_gbp"] + 0.005, row["booking_ref"]


def test_the_40_pound_rule_holds_for_every_problem_refund(db):
    """A problem refund that takes issued + pending past £40 can't be issued without a person approving it."""
    by_booking = {}
    for r in db.execute("SELECT * FROM refunds WHERE kind = 'problem' ORDER BY created_at, refund_id"):
        by_booking.setdefault(r["booking_ref"], []).append(r)
    for ref, refunds in by_booking.items():
        running = 0.0
        for r in refunds:
            if r["status"] in ("issued", "pending_approval"):
                running += r["amount_gbp"]
            if running > 40 and r["status"] == "issued":
                assert r["approved_by"], f"{ref}: refund {r['refund_id']} issued over £40 without approval"


def test_everything_is_synthetic(db):
    for table in ("drivers", "owners"):
        for r in db.execute(f"SELECT email FROM {table}"):
            assert re.fullmatch(r"[a-z.]+\d*@example\.(com|net)", r["email"]), r["email"]
    for r in db.execute("SELECT phone FROM drivers"):
        assert re.fullmatch(r"07700 900\d{3}", r["phone"]), r["phone"]       # Ofcom's drama range
    for r in db.execute("SELECT registration FROM vehicles"):
        assert re.fullmatch(r"[A-Z]{2}\d{2} [A-Z]{3}", r["registration"]), r["registration"]


# --------------------------------------------------------------------------
# The ten test cases in notes/test-bookings.md
# --------------------------------------------------------------------------
# These expectations are written here on purpose, separately from the seed
# script, so the test is a second opinion rather than the script marking its own work.

TEST_CASE_EXPECTATIONS = {
    "JPB-4821937": dict(status="upcoming", total_gbp=18.00, starts_in=timedelta(days=3), refunds=[]),
    "JPB-5530214": dict(status="upcoming", total_gbp=20.00, starts_in=timedelta(hours=2), refunds=[]),
    "JPB-6104478": dict(status="active", total_gbp=12.00, space_type="car_park",
                        access_type="barrier_anpr", refunds=[]),
    "JPB-3987052": dict(status="active", total_gbp=12.00, space_type="driveway", refunds=[]),
    "JPB-7265391": dict(status="completed", total_gbp=65.00, space_type="airport", refunds=[]),
    "JPB-2849603": dict(status="completed", total_gbp=60.00, refunds=[("problem", "issued", 30.00)]),
    "JPB-8173625": dict(status="active", booking_type="monthly", total_gbp=179.99, end_at=None,
                        next_billing_date="2026-10-18", refunds=[]),
    "JPB-1496830": dict(status="cancelled", total_gbp=14.50, refunds=[("cancellation", "issued", 14.50)]),
    "JPB-9052741": dict(status="upcoming", total_gbp=20.00, has_ev_charger=1, refunds=[]),
    "JPB-6618205": dict(status="active", space_type="car_park", opening_hours="06:00-00:00",
                        city="London", end_at="2026-10-05T23:30:00", refunds=[]),
}


@pytest.mark.parametrize("ref", TEST_CASE_EXPECTATIONS)
def test_test_case_exists_with_the_stated_properties(db, ref):
    expected = dict(TEST_CASE_EXPECTATIONS[ref])
    row = db.execute(
        "SELECT b.*, s.space_type, s.access_type, s.has_ev_charger, s.opening_hours, s.city "
        "FROM bookings b JOIN spaces s USING (space_id) WHERE b.booking_ref = ?", (ref,)).fetchone()
    assert row is not None, f"{ref} is missing"

    starts_in = expected.pop("starts_in", None)
    if starts_in is not None:
        assert when(row["start_at"]) - NOW == starts_in
    refunds = expected.pop("refunds")
    actual_refunds = [(r["kind"], r["status"], r["amount_gbp"]) for r in db.execute(
        "SELECT * FROM refunds WHERE booking_ref = ? ORDER BY refund_id", (ref,))]
    assert actual_refunds == refunds

    for column, value in expected.items():
        assert row[column] == pytest.approx(value) if isinstance(value, float) else row[column] == value, column


def test_notes_file_lists_exactly_these_ten_and_matches_the_database(db_path):
    notes = TEST_NOTES_PATH.read_text()
    listed = re.findall(r"^\| (JPB-\d+) \| (\S+@\S+) \|", notes, flags=re.MULTILINE)
    assert [ref for ref, _ in listed] == list(TEST_CASE_EXPECTATIONS)
    # emails in the notes are the driver emails in the database, so the file can't go stale
    assert notes == render_test_notes(db_path), "notes/test-bookings.md is out of date: run --write-notes"
