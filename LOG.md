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

## 2026-10-28 (spec 05)
- Worked: search_kb (BM25 over 229 heading-sized chunks, filler words ignored, audience filter; 9 known questions find their article, 2 vocabulary misses kept as the embeddings baseline); demos on throwaway database copies; README with a code-checked rules table; prompt cap 900 (811 used); 158 tests (cbe2a7c). Outdated-article experiment, "How late can I cancel for free?" x5: before the newest-wins rule 0/5 promised the stale 1-hour policy and 4/5 told the driver an older article disagrees; after it 0/5 and 5/5. The model already compares dates and cancel_booking states the real rule, so the prompt rule is a backstop; retiring kb-015 is the real fix.
- Broke: a stemmer trial made search worse (9/14 vs 11/14), so no stemmer; demo 3's ticket called the driver "she", guessed from the email (prompt now bans guessing name or gender).
- Next: write "Why I built this"; tag v0; then tracing and a golden set starting with the name and gender cases; decide whether the agent should mention stale articles to drivers.
- First iteration: domain brief and 37 invented help-centre articles with two traps; a deterministic synthetic database (200 drivers, 452 bookings, reserved contact details); an agent loop with a turn cap and an honest automatic hand-off; six tools (look up, cancel, refund, change plate, escalate, search) with money and identity rules enforced in code; a terminal chat with masked logs; 158 tests and three demos.

## 2026-10-29 (spec 06)
- Worked: Langfuse tracing (SDK 5.0.4, EU): a trace per driver turn, a session per conversation, model calls with tokens, latency and our own cost, tool spans with plain-words outcomes, ranked search results; masked via the SDK's hook, proved offline and on stored data; off unless keys are set, failures warn once (eef7a32). Baseline before caching: 9 conversations, median £0.063 each, 2.0 s per call, 3.6 s per turn; run cost £0.51 (431e77a).
- Broke: a real API call hung for 49 minutes (the trace showed it; the 10-minute client timeout didn't end it); the commit check counted an untracked .vscode/ as "dirty" (now tracked files only); my first log filter had the wrong logger name (fixed: a mid-run outage gives one warning).
- Next: spec 06b, prompt caching: ~4,900 tokens of prompt and tools are resent every call (78%+ of input; 88% of cost is input), so rerun --baseline 3 and compare. Later: a shorter API timeout; merge tiny signpost sections in search.

## 2026-10-29 (spec 06b)
- Worked: prompt caching: a 5-minute marker on the system prompt (caches the tools too) plus a top-level marker that follows the conversation, switchable by PROMPT_CACHING (a1caf3c). Same 9 demo conversations and the same 48 calls: median £0.011 per conversation (was £0.063), £0.0020 per call (was £0.0108), 94% of input read from cache, run cost £0.11 (was £0.51); latency barely moved. Prompt version unchanged, aae0c61a (fe4287b).
- Broke: nothing in the agent; one test assumed the system prompt was a plain string (it's now a block that can carry the marker). The run's first call costs more than before (the write premium), and the scripted demos also cache the first driver message, which flatters the result very slightly.
- Next: spec 07, the golden set, now about £0.012 a conversation to run. Later: a shorter API timeout; merge tiny signpost sections in search.

## 2026-10-29 (spec 07)
- Worked: golden set v1: 40 JSON cases (10 smoke) graded by code on the database end state, tool calls, confirmation timing, tickets, citations and a few hard facts; a runner with --smoke/--case/--full, a cost estimate and refusal, bootstrap and Wilson intervals, masked transcripts; a coverage matrix and a free retrieval set. First full run: 93% of 120 conversations (85%-100%), pass^3 92%, £0.68; graders agreed with George on 10 of 10 (1749663).
- Broke: K01 passed the first smoke run only because the agent wrote "1-hour" (grader fixed); R04's and R03's first scripts ran into the agent's fair-share rule, so they were rewritten. Real failures recorded, not fixed: K01/K02 mention the stale 1-hour article; E05 opens a second ticket (there's no way to add to one). Search on raw driver questions is weak: recall@3 44%.
- Next: spec 08, error analysis of K01, K02 and E05 (retire kb-015? a way to add details to a ticket?); then the judge (spec 09) and simulated drivers (spec 10).
