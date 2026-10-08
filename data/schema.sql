-- Schema for the synthetic bookings database (unofficial prototype, all data invented).
--
-- Conventions:
--   * Money is stored in pounds as REAL, rounded to 2 decimal places by the code that writes it.
--     (Whole pence as integers would avoid tiny floating-point errors, but pounds are easier to read.)
--   * Datetimes are ISO 8601 strings in UK local time with no offset, e.g. '2026-10-05T10:00:00'.
--     One fixed timezone keeps "24 hours before the start" a simple subtraction.
--   * SQLite only enforces foreign keys when each connection runs: PRAGMA foreign_keys = ON;

CREATE TABLE drivers (
    driver_id   TEXT PRIMARY KEY,                       -- e.g. 'D0001'
    name        TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,    -- NOCASE: 'A@x.com' matches 'a@x.com'
    phone       TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE vehicles (
    vehicle_id    TEXT PRIMARY KEY,                     -- e.g. 'V0001'
    driver_id     TEXT NOT NULL REFERENCES drivers (driver_id),
    registration  TEXT NOT NULL,                        -- UK format, e.g. 'AB12 CDE'
    make_model    TEXT
);

CREATE TABLE owners (
    owner_id  TEXT PRIMARY KEY,                         -- e.g. 'O0001'
    name      TEXT NOT NULL,
    email     TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE spaces (
    space_id             TEXT PRIMARY KEY,              -- e.g. 'S0001'
    owner_id             TEXT NOT NULL REFERENCES owners (owner_id),
    title                TEXT NOT NULL,
    space_type           TEXT NOT NULL CHECK (space_type IN
                             ('driveway', 'garage', 'car_park', 'station', 'airport', 'stadium')),
    city                 TEXT NOT NULL,
    postcode_district    TEXT NOT NULL,                 -- e.g. 'SW4'
    access_type          TEXT NOT NULL CHECK (access_type IN
                             ('open', 'barrier_anpr', 'barrier_code', 'key_collection')),
    access_instructions  TEXT NOT NULL,
    opening_hours        TEXT NOT NULL,                 -- '24h' or e.g. '06:00-00:00'
    has_ev_charger       INTEGER NOT NULL CHECK (has_ev_charger IN (0, 1)),
    hourly_gbp           REAL NOT NULL CHECK (hourly_gbp > 0),
    daily_gbp            REAL NOT NULL CHECK (daily_gbp > 0),
    monthly_gbp          REAL CHECK (monthly_gbp > 0)   -- NULL = no monthly parking offered
);

CREATE TABLE bookings (
    booking_ref        TEXT PRIMARY KEY,                -- invented format, e.g. 'JPB-4821937'
    driver_id          TEXT NOT NULL REFERENCES drivers (driver_id),
    space_id           TEXT NOT NULL REFERENCES spaces (space_id),
    vehicle_id         TEXT NOT NULL REFERENCES vehicles (vehicle_id),
    booking_type       TEXT NOT NULL CHECK (booking_type IN ('reservation', 'monthly')),
    start_at           TEXT NOT NULL,
    end_at             TEXT,                            -- NULL = rolling monthly booking
    next_billing_date  TEXT,                            -- 'YYYY-MM-DD', monthly only
    status             TEXT NOT NULL CHECK (status IN
                           ('upcoming', 'active', 'completed', 'cancelled')),
    price_gbp          REAL NOT NULL CHECK (price_gbp >= 0),
    fee_gbp            REAL NOT NULL CHECK (fee_gbp >= 0),
    total_gbp          REAL NOT NULL,
    created_at         TEXT NOT NULL,

    -- total = price + fee (allowing for floating-point dust)
    CHECK (ABS(total_gbp - (price_gbp + fee_gbp)) < 0.005),
    -- a reservation always has an end; only monthly bookings have a billing date
    CHECK (booking_type = 'monthly' OR end_at IS NOT NULL),
    CHECK (booking_type = 'monthly' OR next_billing_date IS NULL),
    CHECK (end_at IS NULL OR end_at > start_at)
);

CREATE TABLE refunds (
    refund_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_ref  TEXT NOT NULL REFERENCES bookings (booking_ref),
    amount_gbp   REAL NOT NULL CHECK (amount_gbp > 0),
    kind         TEXT NOT NULL CHECK (kind IN ('cancellation', 'problem')),
    status       TEXT NOT NULL CHECK (status IN ('issued', 'pending_approval', 'rejected')),
    reason       TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    approved_by  TEXT                                   -- NULL until a person approves
);

CREATE TABLE escalations (
    escalation_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id      TEXT REFERENCES drivers (driver_id), -- NULL if the person isn't identified
    booking_ref    TEXT REFERENCES bookings (booking_ref),
    category       TEXT NOT NULL,                       -- values to be fixed by the tools spec
    urgency        TEXT NOT NULL,                       -- values to be fixed by the tools spec
    summary        TEXT NOT NULL,
    created_at     TEXT NOT NULL
);

CREATE INDEX idx_vehicles_driver  ON vehicles (driver_id);
CREATE INDEX idx_bookings_driver  ON bookings (driver_id);
CREATE INDEX idx_bookings_space   ON bookings (space_id);
CREATE INDEX idx_refunds_booking  ON refunds (booking_ref);
