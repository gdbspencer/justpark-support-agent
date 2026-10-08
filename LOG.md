## 2026-10-07
- Worked: repo, domain brief and 37 KB articles (incl. both traps) done in one session; tests pass and catch bad front matter. Installed uv, Python 3.12, and re-authed GitHub as gdbspencer.
- Broke: nothing major. gh was logged in as the wrong account (fixed); logs/ gitignore needed a !logs/.gitkeep exception.
- Next: seed script and SQLite store; check invented KB facts (payouts, billing retries, owner-cancel refund) before the agent relies on them; decide what to do about kb-015.

## 2026-10-08
- Worked: reviewed and approved all 21 articles from batches 3–5; fixed the booking-fee conflict (fee follows the cancellation policy, no non-refundable fees); listed 15 invented policies in the domain brief.
- Broke: nothing. Found the same fee idea in kb-016 as well as kb-022, so the search before editing paid off.
- Next: spec 02 (schema and seed data) — make sure total_gbp/fee_gbp support the 50% rule and an owner-payout record if we want it; decide whether to retire kb-015 or filter retrieval by date.

## 2026-10-08 (Tuesday)
- Worked: schema, deterministic seed (452 bookings, 38 refunds) and ten test cases in notes/test-bookings.md; 73 tests pass. Mutation checks proved the tests fail when the data or policy is wrong.
- Broke: an upcoming monthly booking was "created" after NOW; a test caught it. Spec mismatches: "locked in" case can't be late evening at NOW=10:00, and cancellation refunds push the refund count to 38.
- Next: Thursday's tools should reuse cancellation_fraction() and the cumulative £40 rule; confirm escalation category/urgency values; decide on kb-015.

## 2026-10-08 (Wednesday)
- Worked: tool-use loop, lookup_booking, system prompt, rich chat and masked logs; first live lookup answered correctly with only tool facts. Model is claude-sonnet-5-5 (spec's claude-sonnet-5 is outdated) at low effort; 100 tests pass.
- Broke: .env.example got renamed to .env (restored). A mutation check left stale .pyc files, so Python saw MAX_TURNS=3 — caught by a test; use PYTHONDONTWRITEBYTECODE=1 for future mutation checks.
- Next: Thursday's write tools (cancel, refund, update_vehicle) with customer_confirmed and the £40 rule; escalation; decide on the "Thanks, Bradley" name-guessing; consider prompt caching.
