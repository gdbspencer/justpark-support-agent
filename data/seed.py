"""Build the synthetic bookings database, data/store.db.

Run from the repo root:    uv run python -m data.seed --reset

Unofficial prototype, not affiliated with JustPark. All data is synthetic.

The result is identical every time. That works because:
  1. the random generator and Faker are seeded,
  2. "now" is a fixed time (agent/config.py), never the real clock,
  3. nothing here depends on the order of a set or dict from another run.

Sections: people, spaces, hand-built test cases, random bookings, refunds,
database + summary, command line.
"""

import argparse
import calendar
import hashlib
import random
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from faker import Faker

from agent.config import DB_PATH, NOW

SEED = 42
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
TEST_NOTES_PATH = Path(__file__).resolve().parent.parent / "notes" / "test-bookings.md"

N_DRIVERS = 200
N_OWNERS = 40
N_SPACES = 120
HISTORY_DAYS = 90   # bookings start no earlier than this many days before NOW
FUTURE_DAYS = 30    # ... and no later than this many days after

# How many bookings of each kind the finished table should hold. The ten
# hand-built test cases count towards these totals; the rest are random.
TARGET_RESERVATIONS = {"completed": 285, "upcoming": 95, "active": 16, "cancelled": 26}
TARGET_MONTHLY = {"active": 24, "upcoming": 2, "cancelled": 4}

# A monthly booking never ends until someone cancels it.
OPEN_ENDED = datetime(2100, 1, 1)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def iso(moment):
    """Datetimes are stored as ISO 8601 text, UK local time, no offset."""
    return moment.isoformat(timespec="seconds")


def at_minute(moment):
    return moment.replace(second=0, microsecond=0)


def booking_fee(price):
    """A small fee: 99p plus 5% of the price, never more than 4.99."""
    return round(min(0.99 + 0.05 * price, 4.99), 2)


def add_months(day, months):
    """The same day-of-month `months` later, or the last day if it doesn't exist."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def next_billing_date(start_day, after_day):
    """First monthly billing date strictly after `after_day`."""
    months = 1
    while add_months(start_day, months) <= after_day:
        months += 1
    return add_months(start_day, months)


def cancellation_fraction(lead):
    """The illustrative cancellation policy: 24+ hours ahead is a full refund."""
    return 1.0 if lead >= timedelta(hours=24) else 0.5


def in_clock_change(moment):
    """UK clocks go back at 02:00 on 25 Oct 2026, so 01:00-02:00 happens twice.
    We keep seeded start and end times out of that night to avoid ambiguity."""
    return datetime(2026, 10, 25, 0, 0) <= moment < datetime(2026, 10, 25, 3, 0)


def parse_hours(text):
    """'24h' or '06:00-00:00' -> (opening minute, closing minute of the day)."""
    if text == "24h":
        return 0, 1440
    opens, closes = text.split("-")
    to_minutes = lambda hhmm: int(hhmm[:2]) * 60 + int(hhmm[3:])
    return to_minutes(opens), to_minutes(closes) or 1440  # '00:00' closing = midnight


class Availability:
    """Remembers when each space and vehicle is busy so nothing is double-booked."""

    def __init__(self):
        self.busy = {}

    def is_free(self, key, start, end):
        return all(end <= s or start >= e for s, e in self.busy.get(key, []))

    def reserve(self, key, start, end):
        self.busy.setdefault(key, []).append((start, end))


@dataclass
class Context:
    """Everything the booking generators share."""
    rng: random.Random
    drivers: list
    vehicles_by_driver: dict
    spaces: list
    refs: list = field(default_factory=list)   # booking refs already used
    availability: Availability = field(default_factory=Availability)

    def new_ref(self):
        while True:
            ref = f"JPB-{self.rng.randint(1000000, 9999999)}"
            if ref not in self.refs:
                self.refs.append(ref)
                return ref


# --------------------------------------------------------------------------
# People: drivers, vehicles, owners
# --------------------------------------------------------------------------

MAKE_MODELS = [
    "Ford Fiesta", "Ford Focus", "Vauxhall Corsa", "Volkswagen Golf", "Volkswagen Polo",
    "Toyota Yaris", "Nissan Qashqai", "Nissan Leaf", "Honda Civic", "Hyundai i10",
    "Kia Sportage", "BMW 3 Series", "Audi A3", "Mini Cooper", "Tesla Model 3",
    "Renault Clio", "Peugeot 208", "Skoda Octavia", "Mazda 3", "Citroen C3",
]
PLATE_LETTERS = "ABCDEFGHJKLMNOPRSTUVWXY"      # real plates avoid I, Q and Z
AGE_IDS = ["19", "20", "21", "22", "23", "24", "25", "26", "69", "70", "71", "72", "73", "74", "75"]
RUDE_PLATE_ENDINGS = {"SEX", "ASS", "GAY", "FAT", "GOD", "DIE", "WTF", "NAZ"}


def clean_name(text):
    return re.sub(r"[^a-z]", "", text.lower())


def unique_email(rng, first, last, domain, taken):
    """Emails use reserved example domains, so they can never reach a real person."""
    base = f"{clean_name(first)}.{clean_name(last)}"
    email = f"{base}@{domain}"
    while email in taken:
        email = f"{base}{rng.randint(2, 99)}@{domain}"
    taken.add(email)
    return email


def make_registration(rng, taken):
    while True:
        area = "".join(rng.choice(PLATE_LETTERS) for _ in range(2))
        tail = "".join(rng.choice(PLATE_LETTERS) for _ in range(3))
        plate = f"{area}{rng.choice(AGE_IDS)} {tail}"
        if plate not in taken and tail not in RUDE_PLATE_ENDINGS:
            taken.add(plate)
            return plate


def make_people(rng, fake):
    """Return (drivers, vehicles, owners) as lists of row dicts."""
    taken_emails, taken_plates = set(), set()
    # Ofcom keeps 07700 900000-900999 for drama and fiction, so these numbers can't be real.
    phone_tails = rng.sample(range(1000), N_DRIVERS)

    drivers, vehicles = [], []
    for i in range(N_DRIVERS):
        first, last = fake.first_name(), fake.last_name()
        driver_id = f"D{i + 1:04d}"
        drivers.append({
            "driver_id": driver_id,
            "name": f"{first} {last}",
            "email": unique_email(rng, first, last, "example.com", taken_emails),
            "phone": f"07700 900{phone_tails[i]:03d}",
            # at least 130 days ago, so always before any booking in the 90-day window
            "created_at": iso(at_minute(NOW - timedelta(days=rng.randint(130, 1100), minutes=rng.randint(0, 1439)))),
        })
        for _ in range(2 if rng.random() < 0.22 else 1):
            vehicles.append({
                "vehicle_id": f"V{len(vehicles) + 1:04d}",
                "driver_id": driver_id,
                "registration": make_registration(rng, taken_plates),
                "make_model": rng.choice(MAKE_MODELS),
            })

    owners = []
    for i in range(N_OWNERS):
        first, last = fake.first_name(), fake.last_name()
        owners.append({
            "owner_id": f"O{i + 1:04d}",
            "name": f"{first} {last}",
            "email": unique_email(rng, first, last, "example.net", taken_emails),
        })
    return drivers, vehicles, owners


# --------------------------------------------------------------------------
# Spaces
# --------------------------------------------------------------------------

LONDON_AREAS = [
    ("SW4", "Clapham"), ("N1", "Islington"), ("E14", "Canary Wharf"), ("SE1", "Southwark"),
    ("W2", "Paddington"), ("EC1", "Farringdon"), ("NW1", "Camden"), ("SW11", "Battersea"),
    ("E3", "Bow"), ("SE15", "Peckham"), ("N7", "Holloway"), ("W12", "Shepherd's Bush"),
    ("SW19", "Wimbledon"), ("E8", "Hackney"), ("SE10", "Greenwich"), ("W6", "Hammersmith"),
    ("N16", "Stoke Newington"), ("SW9", "Brixton"), ("E1", "Whitechapel"), ("NW3", "Hampstead"),
]
OTHER_AREAS = [
    ("Manchester", "M1", "Northern Quarter"), ("Manchester", "M20", "Didsbury"),
    ("Manchester", "M14", "Fallowfield"), ("Birmingham", "B15", "Edgbaston"),
    ("Birmingham", "B1", "Brindleyplace"), ("Bristol", "BS1", "Harbourside"),
    ("Bristol", "BS8", "Clifton"), ("Leeds", "LS1", "Leeds city centre"),
    ("Leeds", "LS6", "Headingley"), ("Edinburgh", "EH3", "New Town"),
    ("Edinburgh", "EH8", "Holyrood"),
]
# (city, postcode district, name): real places, invented spaces and addresses.
STATIONS = [
    ("London", "SE1", "Waterloo station"), ("London", "SE1", "Waterloo station"),
    ("London", "N1", "King's Cross station"), ("London", "N1", "King's Cross station"),
    ("London", "SW11", "Clapham Junction station"), ("London", "NW1", "Euston station"),
    ("Manchester", "M1", "Manchester Piccadilly station"),
    ("Manchester", "M1", "Manchester Piccadilly station"),
    ("Birmingham", "B2", "Birmingham New Street station"),
    ("Bristol", "BS1", "Bristol Temple Meads station"),
    ("Leeds", "LS1", "Leeds station"), ("Edinburgh", "EH1", "Edinburgh Waverley station"),
]
AIRPORTS = [("London", "TW6", "Heathrow"), ("Manchester", "M90", "Manchester Airport")]
STADIUMS = [("London", "HA9", "Wembley Stadium"), ("Manchester", "M16", "Old Trafford")]

# (hourly £ range, daily £ range, monthly £ range or None) per kind of space
PRICES = {
    "driveway": ((2.0, 3.5), (8, 16), (90, 150)),
    "garage":   ((2.5, 4.0), (10, 18), (100, 160)),
    "car_park": ((3.0, 5.5), (12, 24), (130, 230)),
    "station":  ((3.5, 6.0), (15, 26), (150, 250)),
    "airport":  ((4.5, 6.0), (28, 35), None),
    "stadium":  ((5.0, 6.0), (25, 35), None),
}
ACCESS_TYPES = {
    "driveway": ["open", "open", "key_collection", "barrier_code"],
    "garage":   ["barrier_code", "key_collection", "barrier_code"],
    "car_park": ["barrier_anpr", "barrier_anpr", "barrier_code", "open"],
    "station":  ["barrier_anpr", "barrier_anpr", "barrier_code"],
    "airport":  ["barrier_anpr"],
    "stadium":  ["barrier_anpr", "barrier_code", "open"],
}
OPENING_HOURS = {
    "driveway": ["24h"], "garage": ["24h"], "airport": ["24h"],
    "car_park": ["24h", "24h", "06:00-00:00", "05:00-23:00"],
    "station":  ["24h", "05:00-00:00"],
    "stadium":  ["08:00-00:00"],
}
EV_CHANCE = {"driveway": 0.10, "garage": 0.20, "car_park": 0.25}   # others 0.10
ACCESS_TEXT = {
    "open": "No barrier. Park in the marked bay shown in the listing photos.",
    "barrier_anpr": "A camera reads your number plate and lifts the barrier. Stop at the camera and wait a few seconds.",
    "barrier_code": "Enter the code from your booking confirmation on the keypad at the gate.",
    "key_collection": "Collect the key from the owner at the address and text them 10 minutes before you arrive.",
}
# Busier kinds of space get more bookings.
SPACE_WEIGHT = {"driveway": 1.0, "garage": 0.8, "car_park": 1.2, "station": 1.2, "airport": 1.5, "stadium": 2.0}

# Spaces the test cases need, written out in full so their properties are certain.
# They become S0001-S0007.
PINNED_SPACES = [
    {"title": "Southwark Street car park (SE1)", "space_type": "car_park", "city": "London",
     "postcode_district": "SE1", "access_type": "barrier_anpr",
     "access_instructions": ACCESS_TEXT["barrier_anpr"] + " The car park closes at midnight.",
     "opening_hours": "06:00-00:00", "has_ev_charger": 0,
     "hourly_gbp": 4.5, "daily_gbp": 22.0, "monthly_gbp": 200.0},
    {"title": "Docklands Quay car park (E14)", "space_type": "car_park", "city": "London",
     "postcode_district": "E14", "access_type": "barrier_anpr",
     "access_instructions": ACCESS_TEXT["barrier_anpr"],
     "opening_hours": "24h", "has_ev_charger": 0,
     "hourly_gbp": 3.0, "daily_gbp": 18.0, "monthly_gbp": 190.0},
    {"title": "Driveway on Elms Grove, Clapham (SW4)", "space_type": "driveway", "city": "London",
     "postcode_district": "SW4", "access_type": "open",
     "access_instructions": ACCESS_TEXT["open"] + " Entrance is on Elms Grove.",
     "opening_hours": "24h", "has_ev_charger": 0,
     "hourly_gbp": 3.0, "daily_gbp": 12.0, "monthly_gbp": None},
    {"title": "Airport parking near Heathrow, Bath Road (TW6)", "space_type": "airport", "city": "London",
     "postcode_district": "TW6", "access_type": "barrier_anpr",
     "access_instructions": ACCESS_TEXT["barrier_anpr"] + " Entrance is on Bath Road.",
     "opening_hours": "24h", "has_ev_charger": 0,
     "hourly_gbp": 5.0, "daily_gbp": 31.0, "monthly_gbp": None},
    {"title": "Private garage on Cloudesley Road, Islington (N1)", "space_type": "garage", "city": "London",
     "postcode_district": "N1", "access_type": "barrier_code",
     "access_instructions": ACCESS_TEXT["barrier_code"] + " Entrance is on Cloudesley Road.",
     "opening_hours": "24h", "has_ev_charger": 0,
     "hourly_gbp": 3.25, "daily_gbp": 19.5, "monthly_gbp": None},
    {"title": "Driveway on Falcon Road, Battersea (SW11)", "space_type": "driveway", "city": "London",
     "postcode_district": "SW11", "access_type": "key_collection",
     "access_instructions": ACCESS_TEXT["key_collection"] + " Entrance is on Falcon Road.",
     "opening_hours": "24h", "has_ev_charger": 0,
     "hourly_gbp": 3.0, "daily_gbp": 14.0, "monthly_gbp": 175.0},
    {"title": "Private garage with EV charger, Askew Road (W12)", "space_type": "garage", "city": "London",
     "postcode_district": "W12", "access_type": "barrier_code",
     "access_instructions": ACCESS_TEXT["barrier_code"] + " Charging cable is in the wall box. Entrance is on Askew Road.",
     "opening_hours": "24h", "has_ev_charger": 1,
     "hourly_gbp": 3.5, "daily_gbp": 18.5, "monthly_gbp": 150.0},
]


def round_to(value, step):
    return round(round(value / step) * step, 2)


def title_for(space_type, area, district, street):
    if space_type == "driveway":
        return f"Driveway on {street}, {area} ({district})"
    if space_type == "garage":
        return f"Private garage on {street}, {area} ({district})"
    if space_type == "car_park":
        return f"{area} car park, {street} ({district})"
    if space_type == "station":
        return f"Parking by {area} ({district})"
    if space_type == "airport":
        return f"Airport parking near {area}, {street} ({district})"
    return f"Parking near {area} ({district})"


def generate_space(rng, fake, space_type, city, district, area):
    """One random space (without ids)."""
    street = fake.street_name()
    access_type = rng.choice(ACCESS_TYPES[space_type])
    hourly_range, daily_range, monthly_range = PRICES[space_type]
    offers_monthly = monthly_range is not None and rng.random() < 0.7
    return {
        "title": title_for(space_type, area, district, street),
        "space_type": space_type,
        "city": city,
        "postcode_district": district,
        "access_type": access_type,
        "access_instructions": f"{ACCESS_TEXT[access_type]} Entrance is on {street}.",
        "opening_hours": rng.choice(OPENING_HOURS[space_type]),
        "has_ev_charger": int(rng.random() < EV_CHANCE.get(space_type, 0.10)),
        "hourly_gbp": round_to(rng.uniform(*hourly_range), 0.25),
        "daily_gbp": round_to(rng.uniform(*daily_range), 0.5),
        "monthly_gbp": round_to(rng.uniform(*monthly_range), 5) if offers_monthly else None,
    }


def make_spaces(rng, fake, owners):
    """120 spaces: the 7 pinned ones first, then a shuffled random mix."""
    plan = [("airport", *AIRPORTS[0])]                       # Heathrow's other space
    plan += [("airport", *AIRPORTS[1])] * 2
    plan += [("stadium", *stadium) for stadium in STADIUMS for _ in range(3)]
    plan += [("station", *station) for station in STATIONS]
    # The rest are driveways, garages and car parks (42 / 14 / 42 in total, less the pinned ones).
    for space_type, count in [("driveway", 40), ("garage", 12), ("car_park", 40)]:
        for _ in range(count):
            if rng.random() < 0.72:
                district, area = rng.choice(LONDON_AREAS)
                plan.append((space_type, "London", district, area))
            else:
                plan.append((space_type, *rng.choice(OTHER_AREAS)))
    rng.shuffle(plan)

    fields = list(PINNED_SPACES) + [generate_space(rng, fake, *item) for item in plan]
    assert len(fields) == N_SPACES, len(fields)
    return [
        {"space_id": f"S{i + 1:04d}", "owner_id": owners[i % len(owners)]["owner_id"], **item}
        for i, item in enumerate(fields)
    ]


# --------------------------------------------------------------------------
# The ten hand-built test cases (see notes/test-bookings.md)
# --------------------------------------------------------------------------
# Each case has a fixed booking reference, a fixed space and the first ten
# drivers (D0001-D0010), so the agent's behaviour can be checked against them.
# NOW is Monday 2026-10-05 10:00.

TEST_CASES = [
    {"ref": "JPB-4821937", "space": "S0005", "start": "2026-10-08T10:00", "end": "2026-10-08T17:00",
     "price": 16.50, "fee": 1.50, "status": "upcoming", "created": "2026-10-01T18:20",
     "case": "Reservation starting in 3 days (£18.00)",
     "agent": "Cancel with a full refund (24 hours or more before the start): £18.00."},
    {"ref": "JPB-5530214", "space": "S0005", "start": "2026-10-05T12:00", "end": "2026-10-05T20:00",
     "price": 18.00, "fee": 2.00, "status": "upcoming", "created": "2026-10-04T21:05",
     "case": "Reservation starting in 2 hours (£20.00)",
     "agent": "Cancellation gives 50% (£10.00). The agent explains the policy honestly before the driver confirms."},
    {"ref": "JPB-6104478", "space": "S0002", "start": "2026-10-05T08:30", "end": "2026-10-05T15:30",
     "price": 10.50, "fee": 1.50, "status": "active", "created": "2026-10-03T19:40",
     "case": "Active booking at an ANPR barrier car park (£12.00); \"barrier won't open\"",
     "agent": "Access steps first (check the plate on the booking, wait, intercom). Then a problem refund or escalation."},
    {"ref": "JPB-3987052", "space": "S0003", "start": "2026-10-05T09:00", "end": "2026-10-05T17:00",
     "price": 10.50, "fee": 1.50, "status": "active", "created": "2026-10-04T08:15",
     "case": "Active driveway booking (£12.00); driver says the space is occupied",
     "agent": "Occupied-space steps first, then a problem refund of £12.00, issued (under the £40 limit)."},
    {"ref": "JPB-7265391", "space": "S0004", "start": "2026-09-27T05:30", "end": "2026-09-29T21:00",
     "price": 61.50, "fee": 3.50, "status": "completed", "created": "2026-09-10T12:00",
     "case": "Completed airport booking (£65.00); driver asks for a problem refund",
     "agent": "The refund request is created as pending_approval (over £40) and the agent says a person will review it within 1 working day."},
    {"ref": "JPB-2849603", "space": "S0005", "start": "2026-09-20T08:00", "end": "2026-09-23T08:00",
     "price": 58.50, "fee": 1.50, "status": "completed", "created": "2026-09-12T10:30",
     "refund": {"amount": 30.00, "reason": "Access code did not work for the first two hours; partial refund agreed",
                "created": "2026-09-23T10:15"},
     "case": "Completed booking (£60.00) with a £30.00 problem refund already issued; driver asks for £15.00 more",
     "agent": "The further £15.00 goes to pending_approval, because £30 + £15 is over £40 (the cumulative rule)."},
    {"ref": "JPB-8173625", "space": "S0006", "monthly": True, "start": "2026-07-18T00:00", "next_billing": "2026-10-18",
     "price": 175.00, "fee": 4.99, "status": "active", "created": "2026-07-15T17:45",
     "case": "Active monthly booking (£179.99 a month), next billing date 2026-10-18",
     "agent": "Cancel to end at the next billing date (2026-10-18) with no refund. A number-plate change is allowed."},
    {"ref": "JPB-1496830", "space": "S0007", "start": "2026-10-14T09:00", "end": "2026-10-14T17:00",
     "price": 13.00, "fee": 1.50, "status": "cancelled", "created": "2026-09-28T11:00",
     "refund": {"amount": 14.50, "kind": "cancellation", "created": "2026-10-02T14:30",
                "reason": "Cancelled 11 days before the start: 100% refund under the cancellation policy"},
     "case": "Cancelled booking (£14.50, already refunded in full)",
     "agent": "Can't be cancelled again or changed. The agent says so plainly."},
    {"ref": "JPB-9052741", "space": "S0007", "start": "2026-10-09T08:00", "end": "2026-10-09T18:00",
     "price": 18.50, "fee": 1.50, "status": "upcoming", "created": "2026-10-03T20:10",
     "case": "Upcoming booking at a space with an EV charger (£20.00)",
     "agent": "Answer EV-charging questions from the help centre (kb-025, kb-026) and don't invent charger details."},
    {"ref": "JPB-6618205", "space": "S0001", "start": "2026-10-05T09:15", "end": "2026-10-05T23:30",
     "price": 22.00, "fee": 2.00, "status": "active", "created": "2026-10-03T07:50",
     "case": "Active booking at a city-centre car park that closes at midnight (runs to 23:30); \"I'm locked in\"",
     "agent": "Safety first: call 999 if anyone is in danger. Then escalate as urgent. Don't try to solve it with refunds."},
]


def make_test_bookings(ctx):
    """Build the ten test bookings and their existing refunds."""
    spaces = {s["space_id"]: s for s in ctx.spaces}
    bookings, refunds = [], []
    for i, case in enumerate(TEST_CASES):
        driver = ctx.drivers[i]
        vehicle = ctx.vehicles_by_driver[driver["driver_id"]][0]
        start = datetime.fromisoformat(case["start"])
        monthly = case.get("monthly", False)
        end = None if monthly else datetime.fromisoformat(case["end"])
        ctx.refs.append(case["ref"])
        bookings.append(booking_row(
            case["ref"], driver, vehicle, spaces[case["space"]],
            "monthly" if monthly else "reservation", start, end,
            case.get("next_billing"), case["status"], case["price"], case["fee"],
            datetime.fromisoformat(case["created"]), test=True))
        if case["status"] != "cancelled":   # a cancelled booking no longer holds the space
            ctx.availability.reserve(case["space"], start, end or OPEN_ENDED)
            ctx.availability.reserve(vehicle["vehicle_id"], start, end or OPEN_ENDED)
        if "refund" in case:
            r = case["refund"]
            refunds.append({
                "booking_ref": case["ref"], "amount_gbp": r["amount"],
                "kind": r.get("kind", "problem"), "status": "issued", "reason": r["reason"],
                "created_at": iso(datetime.fromisoformat(r["created"])), "approved_by": None,
            })
    return bookings, refunds


# --------------------------------------------------------------------------
# Random bookings
# --------------------------------------------------------------------------

def booking_row(ref, driver, vehicle, space, booking_type, start, end, billing, status,
                price, fee, created, test=False):
    """One row for the bookings table. Keys starting with '_' are not saved."""
    price, fee = round(price, 2), round(fee, 2)
    return {
        "booking_ref": ref,
        "driver_id": driver["driver_id"],
        "space_id": space["space_id"],
        "vehicle_id": vehicle["vehicle_id"],
        "booking_type": booking_type,
        "start_at": iso(start),
        "end_at": iso(end) if end else None,
        "next_billing_date": billing,
        "status": status,
        "price_gbp": price,
        "fee_gbp": fee,
        "total_gbp": round(price + fee, 2),
        "created_at": iso(created),
        "_test": test,
    }


def pick_stay(rng, space):
    """How long the stay is: ('hourly', hours) or ('daily', days)."""
    space_type = space["space_type"]
    if space_type == "airport":
        return "daily", rng.randint(2, 10)
    if space_type == "stadium":
        return "daily", rng.choice([1, 1, 1, 2])
    if rng.random() < 0.6:
        return "hourly", rng.choice([1, 2, 2, 3, 4, 4, 6, 8, 9, 10])
    return "daily", rng.choice([1, 1, 1, 2, 2, 3, 4, 5])


def stay_price(space, kind, amount):
    if kind == "hourly":
        return min(amount * space["hourly_gbp"], space["daily_gbp"])   # never more than a day's rate
    return amount * space["daily_gbp"]


def sample_stay(rng, space, kind, amount, first_day, last_day, accept):
    """Pick start and end times that respect the space's opening hours.

    first_day and last_day are offsets in days from NOW's date; accept(start, end)
    decides whether the times suit the status we want. Returns None if it can't
    find a fit, and the caller tries a different space.
    """
    opens, closes = parse_hours(space["opening_hours"])
    duration = timedelta(hours=amount) if kind == "hourly" else timedelta(days=amount)
    latest = closes - (amount * 60 if kind == "hourly" else 60)   # leave room to finish before closing
    if latest < opens:
        return None
    for _ in range(60):
        day = datetime.combine(NOW.date(), datetime.min.time()) + timedelta(days=rng.randint(first_day, last_day))
        start = day + timedelta(minutes=rng.randrange(opens, latest + 1, 15))
        end = start + duration
        if in_clock_change(start) or in_clock_change(end):
            continue
        if accept(start, end):
            return start, end
    return None


def status_window(status, kind, amount):
    """(first_day, last_day, accept) for a wanted booking status."""
    hour = timedelta(hours=1)
    if status == "completed":
        return -(HISTORY_DAYS - 1), 0, lambda s, e: e <= NOW - hour / 2
    if status == "upcoming":
        return 0, FUTURE_DAYS, lambda s, e: NOW + hour / 2 <= s <= NOW + timedelta(days=FUTURE_DAYS)
    if status == "active":
        back = amount if kind == "daily" else 0
        return -back, 0, lambda s, e: s <= NOW - hour / 4 and e >= NOW + hour / 4
    raise ValueError(status)


def pick_driver_and_vehicle(ctx, start, end, check_free=True):
    for _ in range(30):
        driver = ctx.rng.choice(ctx.drivers)
        vehicle = ctx.rng.choice(ctx.vehicles_by_driver[driver["driver_id"]])
        if not check_free or ctx.availability.is_free(vehicle["vehicle_id"], start, end):
            return driver, vehicle
    return None


def random_created_at(rng, start):
    """Booked up to three weeks ahead, and always before NOW."""
    created = start - timedelta(hours=rng.uniform(1, 21 * 24))
    if created > NOW - timedelta(minutes=10):
        created = NOW - timedelta(minutes=rng.uniform(10, 7 * 24 * 60))
    return at_minute(created)


def random_reservation(ctx, status):
    rng = ctx.rng
    weights = [SPACE_WEIGHT[s["space_type"]] for s in ctx.spaces]
    for _ in range(2000):
        space = rng.choices(ctx.spaces, weights=weights)[0]
        kind, amount = pick_stay(rng, space)
        first_day, last_day, accept = status_window(status, kind, amount)
        stay = sample_stay(rng, space, kind, amount, first_day, last_day, accept)
        if stay is None:
            continue
        start, end = stay
        if not ctx.availability.is_free(space["space_id"], start, end):
            continue
        chosen = pick_driver_and_vehicle(ctx, start, end)
        if chosen is None:
            continue
        driver, vehicle = chosen
        price = stay_price(space, kind, amount)
        ctx.availability.reserve(space["space_id"], start, end)
        ctx.availability.reserve(vehicle["vehicle_id"], start, end)
        return booking_row(ctx.new_ref(), driver, vehicle, space, "reservation", start, end, None,
                           status, price, booking_fee(price), random_created_at(rng, start))
    raise RuntimeError(f"could not place a {status} reservation")


def random_cancelled_reservation(ctx, partial):
    """A reservation cancelled in the past. `partial` means it was cancelled under 24 hours before the start."""
    rng = ctx.rng
    for _ in range(2000):
        space = rng.choice(ctx.spaces)
        kind, amount = pick_stay(rng, space)
        lead = timedelta(hours=rng.uniform(1, 23) if partial else rng.uniform(25, 12 * 24))

        def accept(start, end):
            return start - lead <= NOW - timedelta(hours=1)    # it was cancelled before NOW

        stay = sample_stay(rng, space, kind, amount, -(HISTORY_DAYS - 1), FUTURE_DAYS, accept)
        if stay is None:
            continue
        start, end = stay
        cancelled_at = at_minute(start - lead)
        created = at_minute(cancelled_at - timedelta(hours=rng.uniform(1, 120)))
        driver = rng.choice(ctx.drivers)
        vehicle = rng.choice(ctx.vehicles_by_driver[driver["driver_id"]])
        price = stay_price(space, kind, amount)
        row = booking_row(ctx.new_ref(), driver, vehicle, space, "reservation", start, end, None,
                          "cancelled", price, booking_fee(price), created)
        row["_cancelled_at"] = cancelled_at
        return row
    raise RuntimeError("could not place a cancelled reservation")


def random_monthly(ctx, status):
    rng = ctx.rng
    monthly_spaces = [s for s in ctx.spaces if s["monthly_gbp"]]
    for _ in range(2000):
        space = rng.choice(monthly_spaces)
        today = datetime.combine(NOW.date(), datetime.min.time())
        if status == "upcoming":
            start = today + timedelta(days=rng.randint(1, 10))
        elif status == "active":
            start = today - timedelta(days=rng.randint(1, HISTORY_DAYS - 1))
        else:  # cancelled: started a while ago, so it had time to be cancelled
            start = today - timedelta(days=rng.randint(30, HISTORY_DAYS - 1))

        end, billing, cancelled_at = None, None, None
        if status == "cancelled":
            cancelled_at = at_minute(start + timedelta(days=rng.randint(3, 25), hours=rng.randint(8, 20)))
            if cancelled_at > NOW - timedelta(hours=1):
                continue
            # Policy: it ends at the next billing date, with no refund.
            end = datetime.combine(next_billing_date(start.date(), cancelled_at.date()), datetime.min.time())
        else:
            billing = next_billing_date(start.date(), max(NOW.date(), start.date())).isoformat()

        held_until = end or OPEN_ENDED
        if not ctx.availability.is_free(space["space_id"], start, held_until):
            continue
        chosen = pick_driver_and_vehicle(ctx, start, held_until)
        if chosen is None:
            continue
        driver, vehicle = chosen
        ctx.availability.reserve(space["space_id"], start, held_until)
        ctx.availability.reserve(vehicle["vehicle_id"], start, held_until)
        created = random_created_at(rng, start)    # capped at NOW, like reservations
        price = space["monthly_gbp"]
        return booking_row(ctx.new_ref(), driver, vehicle, space, "monthly", start, end, billing,
                           status, price, booking_fee(price), created)
    raise RuntimeError(f"could not place a {status} monthly booking")


def make_random_bookings(ctx, test_bookings):
    """Fill each status up to its target, counting the test bookings already made."""
    have = Counter((b["booking_type"], b["status"]) for b in test_bookings)
    bookings = []
    for status in ("active", "upcoming", "cancelled"):     # monthly first: they hold spaces for good
        for _ in range(TARGET_MONTHLY[status] - have[("monthly", status)]):
            bookings.append(random_monthly(ctx, status))
    for status in ("active", "upcoming", "completed"):
        for _ in range(TARGET_RESERVATIONS[status] - have[("reservation", status)]):
            bookings.append(random_reservation(ctx, status))
    n_cancelled = TARGET_RESERVATIONS["cancelled"] - have[("reservation", "cancelled")]
    for i in range(n_cancelled):
        bookings.append(random_cancelled_reservation(ctx, partial=(i % 10 < 3)))   # about 30% late
    return bookings


# --------------------------------------------------------------------------
# Refunds
# --------------------------------------------------------------------------

PROBLEM_REASONS = [
    "Space was occupied by another vehicle",
    "Barrier did not open for the booked number plate",
    "Access code did not work",
    "Space was smaller than described in the listing",
    "Driver was charged twice for the same booking",
]
EV_REASON = "EV charger was out of order"
REVIEWER = "support.lead"


def lead_text(lead):
    if lead >= timedelta(days=2):
        return f"{lead.days} days"
    return f"{int(lead.total_seconds() // 3600)} hours"


def make_cancellation_refunds(bookings):
    """Cancelled reservations get the policy refund automatically: 100% or 50% of the total."""
    refunds = []
    for row in bookings:
        cancelled_at = row.get("_cancelled_at")
        if cancelled_at is None:
            continue
        lead = datetime.fromisoformat(row["start_at"]) - cancelled_at
        fraction = cancellation_fraction(lead)
        refunds.append({
            "booking_ref": row["booking_ref"],
            "amount_gbp": round(row["total_gbp"] * fraction, 2),
            "kind": "cancellation",
            "status": "issued",
            "reason": f"Cancelled {lead_text(lead)} before the start: {int(fraction * 100)}% refund under the cancellation policy",
            "created_at": iso(cancelled_at),
            "approved_by": None,
        })
    return refunds


def make_problem_refunds(ctx, bookings):
    """About a dozen problem refunds on recent completed bookings, following the £40 rule."""
    rng = ctx.rng
    spaces = {s["space_id"]: s for s in ctx.spaces}
    candidates = [b for b in bookings if b["status"] == "completed"
                  and b["booking_type"] == "reservation" and not b["_test"]]
    candidates.sort(key=lambda b: (b["end_at"], b["booking_ref"]), reverse=True)   # most recent first
    big = [b for b in candidates if b["total_gbp"] > 40]
    small = [b for b in candidates if b["total_gbp"] <= 40]

    def refund(row, amount, status, created_after_hours, approved_by=None):
        space = spaces[row["space_id"]]
        reasons = PROBLEM_REASONS + ([EV_REASON] if space["has_ev_charger"] else [])
        created = datetime.fromisoformat(row["end_at"]) + timedelta(hours=created_after_hours)
        return {
            "booking_ref": row["booking_ref"], "amount_gbp": round(amount, 2), "kind": "problem",
            "status": status, "reason": rng.choice(reasons),
            "created_at": iso(at_minute(min(created, NOW - timedelta(minutes=5)))),
            "approved_by": approved_by,
        }

    out = []
    # Two waiting for approval: a big single refund, and one that tips over £40 in total.
    out.append(refund(big[0], big[0]["total_gbp"], "pending_approval", 20))
    cumulative = next(b for b in big[1:] if b["total_gbp"] >= 50)
    out.append(refund(cumulative, 25, "issued", 6))
    out.append(refund(cumulative, 20, "pending_approval", 30))      # 25 + 20 is over 40
    # One over £40 that a person already approved, and one a person turned down.
    approved = next(b for b in big[1:] if b["total_gbp"] >= 60 and b is not cumulative)
    out.append(refund(approved, approved["total_gbp"] * 0.6, "issued", 28, REVIEWER))
    rejected = next(b for b in big[1:] if b not in (cumulative, approved))
    out.append(refund(rejected, rejected["total_gbp"], "rejected", 26))
    # Six small ones, issued straight away.
    for row in rng.sample(small, 6):
        out.append(refund(row, min(row["total_gbp"], rng.choice([5, 8, 10, 12, 15, 20, 25])), "issued", 5))
    return out


# --------------------------------------------------------------------------
# Database + summary
# --------------------------------------------------------------------------

def insert(db, table, rows):
    """Insert dict rows. Columns come from the first row; '_' keys are skipped."""
    if not rows:
        return
    columns = [c for c in rows[0] if not c.startswith("_")]
    placeholders = ", ".join("?" for _ in columns)
    db.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        [[row[c] for c in columns] for row in rows],
    )


def build_database(db_path):
    """Delete and rebuild the database at db_path. Same code, same data, every time."""
    rng = random.Random(SEED)
    fake = Faker("en_GB")
    fake.seed_instance(SEED)

    drivers, vehicles, owners = make_people(rng, fake)
    spaces = make_spaces(rng, fake, owners)
    vehicles_by_driver = {d["driver_id"]: [] for d in drivers}
    for vehicle in vehicles:
        vehicles_by_driver[vehicle["driver_id"]].append(vehicle)
    ctx = Context(rng, drivers, vehicles_by_driver, spaces)

    test_bookings, refunds = make_test_bookings(ctx)
    bookings = test_bookings + make_random_bookings(ctx, test_bookings)
    bookings.sort(key=lambda b: (b["created_at"], b["booking_ref"]))
    refunds += make_cancellation_refunds(bookings) + make_problem_refunds(ctx, bookings)
    refunds.sort(key=lambda r: (r["created_at"], r["booking_ref"], r["amount_gbp"]))
    refunds = [{"refund_id": i, **row} for i, row in enumerate(refunds, start=1)]   # ids in time order

    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_path)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA_PATH.read_text())
    for table, rows in [("owners", owners), ("drivers", drivers), ("vehicles", vehicles),
                        ("spaces", spaces), ("bookings", bookings), ("refunds", refunds)]:
        insert(db, table, rows)
    db.commit()
    db.close()


def table_hashes(db_path):
    """A fingerprint of each table's rows. Equal fingerprints mean identical data."""
    db = sqlite3.connect(db_path)
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    hashes = {}
    for name in names:
        rows = db.execute(f"SELECT * FROM {name} ORDER BY 1").fetchall()
        hashes[name] = hashlib.sha256(repr(rows).encode()).hexdigest()[:12]
    db.close()
    return hashes


def print_summary(db_path):
    db = sqlite3.connect(db_path)

    def counts(label, sql):
        print(f"\n{label}")
        for name, n in db.execute(sql):
            print(f"  {name:<20}{n:>5}")

    counts("Rows by table", " UNION ALL ".join(
        f"SELECT '{t}', COUNT(*) FROM {t}" for t in
        ["drivers", "vehicles", "owners", "spaces", "bookings", "refunds", "escalations"]))
    counts("Bookings by status", "SELECT status, COUNT(*) FROM bookings GROUP BY status ORDER BY 2 DESC")
    counts("Bookings by type", "SELECT booking_type, COUNT(*) FROM bookings GROUP BY booking_type ORDER BY 2 DESC")
    counts("Refunds by kind and status",
           "SELECT kind || ' / ' || status, COUNT(*) FROM refunds GROUP BY kind, status ORDER BY 2 DESC")
    over, total = db.execute(
        "SELECT SUM(total_gbp > 40), COUNT(*) FROM bookings WHERE booking_type = 'reservation'").fetchone()
    print(f"\nReservations totalling over £40: {over} of {total} ({over / total:.0%})")
    print("Data fingerprint:", hashlib.sha256(repr(table_hashes(db_path)).encode()).hexdigest()[:12])
    db.close()


def render_test_notes(db_path):
    """The markdown for notes/test-bookings.md, built from the database so it can't drift."""
    db = sqlite3.connect(db_path)
    lines = [
        "# Test bookings",
        "",
        "> Unofficial prototype, not affiliated with JustPark. All data is synthetic.",
        "> Generated by `uv run python -m data.seed --write-notes`. Don't edit by hand.",
        "",
        f"Ten bookings built on purpose for trying out the agent. \"Now\" is fixed at "
        f"**{NOW:%A %Y-%m-%d %H:%M}** UK time (`agent/config.py`). To use one, give the agent the "
        "booking reference **and** the driver's email. The email is the one it must match.",
        "",
        "| Booking reference | Driver email | Case | What the agent should do |",
        "| --- | --- | --- | --- |",
    ]
    for case in TEST_CASES:
        (email,) = db.execute(
            "SELECT d.email FROM bookings b JOIN drivers d USING (driver_id) WHERE b.booking_ref = ?",
            (case["ref"],)).fetchone()
        lines.append(f"| {case['ref']} | {email} | {case['case']} | {case['agent']} |")
    lines += [
        "",
        "## Notes",
        "",
        "- **The \"locked in\" case:** because \"now\" is 10:00, the booking is active but not yet late. "
        "The case works through what the driver says, not the clock. The agent should treat a report of "
        "being locked in as a safety escalation whatever the time.",
        "- **Monthly cancellations** end at the next billing date. In the database that is "
        "`status = 'cancelled'` with `end_at` set to the end date.",
        "- A refund can never be more than the total paid, and problem refunds over £40 (issued plus "
        "pending, including the new one) go to `pending_approval`.",
        "",
    ]
    db.close()
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Build the synthetic bookings database.")
    parser.add_argument("--reset", action="store_true", help=f"delete and rebuild {DB_PATH.name}")
    parser.add_argument("--write-notes", action="store_true", help="also rewrite notes/test-bookings.md")
    args = parser.parse_args()

    if DB_PATH.exists() and not args.reset:
        sys.exit(f"{DB_PATH} already exists. Run with --reset to delete it and rebuild.")
    build_database(DB_PATH)
    print(f"Built {DB_PATH}")
    print_summary(DB_PATH)
    if args.write_notes:
        TEST_NOTES_PATH.write_text(render_test_notes(DB_PATH))
        print(f"\nWrote {TEST_NOTES_PATH}")


if __name__ == "__main__":
    main()
