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

## 2026-10-08 (session 3)
- Worked: agent loop, lookup_booking, system prompt, terminal chat and masked logs (0f9eb8d). Model is claude-sonnet-5-5; 100 tests pass.
- Broke: .env.example went missing (restored, key confirmed never committed). A mutation check ran against stale compiled files; a test caught it, and CLAUDE.md now says how to avoid it. The agent guessed a driver's name from their email; fixed in the prompt, and it's the first eval case.
- Next: spec 04 (write tools, the £40 rule, escalation).
