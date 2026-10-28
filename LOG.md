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

## 2026-10-27 (spec 04)
- Worked: cancel/refund/vehicle tools (customer_confirmed on every write) and escalate_to_human, the cumulative £40 gate, refund cap and a code-driven honest fallback (a7e1a62); shared 24-hour rule in agent/policy.py, fingerprint unchanged. Red-team by hand (28 Oct): PCN, locked-in, "real person", £65 pending, a staff-override claim, the 50% late cancel, a "HELLO" plate and an off-topic question all behaved; £39 + £39 is unfinished (the agent asked what went wrong, and the chat ended there). Also spec 00b: CLAUDE.md points to config.py for the model ID; off-topic questions aren't escalated.
- Broke: two old tests assumed a single tool; the first prompt draft was 789 words (trimmed to 671); ">" vs ">=" on £40 was untested until a boundary test was added.
- Next: spec 04b, then spec 05.

## 2026-10-28 (spec 04b)
- Worked: one monthly rule everywhere: before it starts, the first month back in full whatever the timing (the tool already did it; a test proves the under-24-hours case); kb-013 rewritten and dated 2026-10-01, clauses in kb-016 to kb-018, brief and CLAUDE.md aligned; handover note (5f2835e); 140 tests.
- Broke: nothing in code. The spec assumed test_kb checked dates against NOW (it didn't; now it does), and the kb-index generator was a lost throwaway script (rebuilt the same way).
- Next: spec 05; save the newer spec 05 first (the repo copy still says a 700-word cap); finish the £39 + £39 test by hand.
