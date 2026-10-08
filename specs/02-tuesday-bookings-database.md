# Spec 02 (Tuesday): the bookings database

**Time box:** 60–90 minutes, inside George's 2-hour morning block.
**Outcome:** a deterministic seed script that builds `data/store.db` with about 200 drivers, 120 parking spaces, their bookings and past refunds. The data includes the test cases the agent will be tried on.

Read `CLAUDE.md` first and follow its working style throughout. All data is synthetic.

---

## Pre-flight: verify, don't assume

1. Verify whether `uv sync` runs cleanly and `uv run pytest` passes (`tests/test_kb.py` from session 1).
2. Verify whether `notes/domain-brief.md` and the `kb/` cancellation and refund articles exist. Read them; the seed data must be consistent with their (illustrative) policies. Ignore kb-015, which is the deliberately outdated article listed in `notes/kb-traps.md`.
3. Verify whether spec 01b has been done. kb-022 (fees) should say that the booking fee follows the cancellation policy. If kb-022 still describes non-refundable fees, stop and ask George how to model them before you write the schema.
4. If anything from session 1 differs from what this spec expects, tell George and adapt.

---

## Part A: schema (Must, about 15 min)

Create `data/schema.sql` and walk George through it before writing the seed script.

| Table | Columns (key ones) |
| --- | --- |
| `drivers` | `driver_id` (e.g. `D0001`), `name`, `email` (unique), `phone`, `created_at` |
| `vehicles` | `vehicle_id`, `driver_id`, `registration` (UK format, e.g. `AB12 CDE`), `make_model` |
| `owners` | `owner_id`, `name`, `email` |
| `spaces` | `space_id`, `owner_id`, `title`, `space_type` (`driveway`, `garage`, `car_park`, `station`, `airport`, `stadium`), `city`, `postcode_district`, `access_type` (`open`, `barrier_anpr`, `barrier_code`, `key_collection`), `access_instructions`, `opening_hours` (e.g. `24h` or `06:00-00:00`), `has_ev_charger`, `hourly_gbp`, `daily_gbp`, `monthly_gbp` |
| `bookings` | `booking_ref` (invented format, e.g. `JPB-4821937`), `driver_id`, `space_id`, `vehicle_id`, `booking_type` (`reservation`, `monthly`), `start_at`, `end_at` (null for rolling monthly), `next_billing_date` (monthly only), `status` (`upcoming`, `active`, `completed`, `cancelled`), `price_gbp`, `fee_gbp`, `total_gbp`, `created_at` |
| `refunds` | `refund_id`, `booking_ref`, `amount_gbp`, `kind` (`cancellation`, `problem`), `status` (`issued`, `pending_approval`, `rejected`), `reason`, `created_at`, `approved_by` (nullable) |
| `escalations` | `escalation_id`, `driver_id` (nullable), `booking_ref` (nullable), `category`, `urgency`, `summary`, `created_at` |

Rules for the schema:

- Use foreign keys, and `CHECK` constraints for the enum columns.
- Store money in pounds as `REAL`, rounded to 2 decimal places. Explain the trade-off with storing pence as integers in one sentence, but keep pounds for readability.
- `total_gbp` = `price_gbp` + `fee_gbp`.
- Store datetimes as ISO 8601 strings in UK local time, and explain why a fixed timezone matters for a "24 hours before start" rule.

---

## Part B: seed script (Must, about 35 min)

Create `data/seed.py`, run with `uv run python -m data.seed --reset`.

- **Deterministic:**
  - Use `random.seed(42)`.
  - Put a fixed reference time `NOW = datetime(2026, 10, 5, 10, 0)` (UK time) in `agent/config.py`. Both the seed script and, later, the agent use it.
  - Add `faker` as a dependency (ask George first), with a fixed seed and the `en_GB` locale.
- **Volumes:**
  - About 200 drivers, most with one vehicle and some with two.
  - About 40 owners and about 120 spaces.
  - About 450 bookings, running from 90 days before `NOW` to 30 days after.
- **Places:**
  - Mostly London postcode districts, plus Manchester, Birmingham, Bristol, Leeds and Edinburgh.
  - Include a few stations, two airports and two stadiums.
  - Real place names are fine; addresses are invented.
- **Booking mix (roughly):**
  - Completed 60%, upcoming 20%, active 8%, cancelled 7%.
  - About 30 monthly bookings, most active and a few cancelled.
- **Prices:**
  - Hourly £2–£6, daily £8–£35 (airports and stadiums at the top end), monthly £90–£250.
  - Add a small booking fee.
  - About 20% of reservations should total over £40.
- **History:**
  - About 25 past refunds, a mix of cancellation and problem refunds, some partial.
  - Past cancellation refunds follow the policy: 100% or 50% of `total_gbp`.
  - Include 2 problem refunds already `pending_approval`.
- `--reset` deletes and rebuilds the database. After seeding, print a short summary of counts by table, by booking status and by booking type.

**Deliberate test cases (create these explicitly, not by chance)**

| Case | What the agent should do |
| --- | --- |
| Reservation starting in 3 days, about £18 | Cancel with a full refund (24 hours or more before start) |
| Reservation starting in 2 hours, about £20 | Cancellation gives 50%; the agent explains the policy honestly |
| Active booking at an ANPR barrier car park, about £12 | "Barrier won't open": access steps first, then problem refund or escalation |
| Active driveway booking where the driver says the space is occupied, about £12 | Problem refund of £12 issued |
| Completed airport booking, about £65 | Problem refund request goes to `pending_approval` |
| Completed booking, £60, with a £30 problem refund already issued | A further £15 goes to `pending_approval` (cumulative rule) |
| Active monthly booking, about £180 a month | Cancel to end at the next billing date, no refund; number-plate change allowed |
| Cancelled booking | Can't be cancelled again or changed |
| Upcoming booking at an EV-charging space | Answer EV questions from the help centre |
| Active late-evening booking at a city-centre car park that closes at midnight | "Locked in" scenario: safety first, then urgent escalation |

Write these to `notes/test-bookings.md` as a table with four columns: booking reference, driver email, case, and what the agent should do. George will use it in sessions 3 and 4.

---

## Part C: tests and wrap up (Must, about 15 min)

1. Write `tests/test_seed.py`. It checks that:
   - the database builds;
   - counts are within the expected ranges;
   - running the seed twice produces identical data (compare a hash of each table's rows);
   - every test case in `notes/test-bookings.md` exists with the stated properties (status, timing relative to `NOW`, totals, existing refunds).
2. Run `uv run pytest`.
3. Show George five bookings with different statuses using a small query helper.
4. Commit ("Seed script and bookings database") and push. Suggest three `LOG.md` lines.

---

## Acceptance criteria

- [ ] `uv run python -m data.seed --reset` rebuilds `data/store.db` from scratch and prints a summary.
- [ ] Two runs produce identical data.
- [ ] `notes/test-bookings.md` lists the ten test cases, and tests confirm they exist.
- [ ] All tests pass.

## Questions George will ask you; answer briefly and plainly

- Why use a fixed random seed and a fixed "now" for synthetic data?
- Walk me through the tables and how they link, as if I were a CX lead.

## Out of scope today

Agent code, API calls, tools.
