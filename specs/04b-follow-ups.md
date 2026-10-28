# Spec 04b: follow-ups after spec 04

**Version:** 28 October 2026.
**Time box:** about 30–40 minutes. Everything here is **Must** except Part D.
**Outcome:** one simple rule for cancelling a monthly booking that hasn't started yet, the same in the tool, the tests, the help centre and the domain brief; and the handover brought up to date.

Read `CLAUDE.md` first and follow its working style throughout. All policies are illustrative, not JustPark's real terms.

**First:** save this file verbatim to `specs/04b-follow-ups.md`.

---

## Pre-flight: verify, don't assume

1. Verify whether the working tree is clean at commit `a7e1a62` (or later) and whether `uv run pytest -q` passes (reported: 137 tests).
2. Verify whether `agent/policy.py` exists and holds the 24-hour rule (reported).
3. Verify whether `kb-013` is the help-centre article about cancelling a **monthly** booking. If it isn't, find the article that is (check `notes/kb-index.md`), tell George, and use that one in Part B.

---

## The decision (George, 28 October)

**A monthly booking that hasn't started yet** (`status = 'upcoming'`) can be cancelled at any time before its start, and the driver gets the **first month back in full** (the whole `total_gbp`, fee included). The 24-hour rule doesn't apply. This is for simplicity.

Unchanged: an **active** monthly booking ends at its next billing date with no refund. Reservations still follow the 24-hour rule.

---

## Part A: the tool and its tests (about 10 min)

1. Verify whether `cancel_booking` already gives a full refund for an upcoming monthly booking **whatever the lead time** (reported: it gives the first month back in full, but check whether the 24-hour rule is applied to it anywhere).
   - If it already does: no code change. Say so.
   - If it doesn't: change it so it does, keeping the rule in `agent/policy.py` next to the 24-hour rule, with a one-line comment giving the reason ("George's choice, 28 Oct: simple and generous").
2. Check how the cancelled booking and refund are stored: `status = 'cancelled'`, a `refunds` row with `kind = 'cancellation'`, `status = 'issued'`, amount = `total_gbp`. Verify whether the booking's `end_at` and `next_billing_date` follow the same convention the seed uses for cancelled monthly bookings; if a never-started booking needs different values, explain what you chose and why.
3. Tests in `tests/test_cancellations.py`, adding any that are missing:
   - An upcoming monthly booking starting **more than** 24 hours after `NOW` → full refund of `total_gbp`.
   - An upcoming monthly booking starting **less than** 24 hours after `NOW` → still a full refund of `total_gbp`. If no seeded booking fits, build one inside the test on the temporary database; **don't change the seed**, because that would change the data fingerprint and the test bookings.
   - Not confirmed → nothing written.
4. Verify whether the `cancel_booking` tool description and the system prompt describe monthly cancellations in a way that still matches. Fix the wording if not, keeping the prompt within its word-count limit.

---

## Part B: the help centre and the domain brief (about 15 min)

1. Update `kb-013` so it states the rule plainly, in the house voice (friendly, clear, calm, British English), still 150–400 words, in your own words:
   - Before a monthly booking starts: cancel any time and get the first month's payment back in full, including the booking fee.
   - Once it has started: cancel any time; it ends at the next billing date, with no partial refund for the rest of that month.
   - Keep any facts in the other monthly articles (`kb-017`, `kb-018`, `kb-019`) consistent. Verify whether any of them say something different about cancelling, and tell George before changing them.
2. Set `kb-013`'s `last_updated` to **2026-10-01**. That date is:
   - not later than `NOW` (2026-10-05), which `tests/test_kb.py` requires;
   - later than `kb-015`'s 2025-09-12, so the outdated-article trap still works.
   **Don't change any other article's date**, and don't touch `kb-015`.
3. Verify whether any test or check assumes the article dates never change (for example a test that pins the newest date at 2026-09-02, or a list of expected dates). If so, update it so that this one deliberate change is allowed, with a comment saying why. Don't loosen it any more than that.
4. Regenerate `notes/kb-index.md` if it lists dates or word counts (use the same method that generated it; verify which).
5. Update `notes/domain-brief.md` so its monthly policy says the same thing. Verify whether `notes/kb-traps.md` needs a line (it shouldn't, unless it mentions `kb-013`).
6. Run `uv run pytest -q`.

---

## Part C: a "Since this was written" note in the handover (about 5 min)

Add a short section at the very top of `notes/handover.md` (below the title and the unofficial-prototype line), headed **"Since this was written (28 October 2026)"**. Leave the rest of the file unchanged. Six bullets at most, one line each, and check each against the code:

- Spec 04 is built (commit `a7e1a62` or the actual commit; give the test count): `cancel_booking`, `issue_refund`, `update_vehicle`, `escalate_to_human`.
- The 24-hour rule now lives in `agent/policy.py`, shared by the seed and the tools.
- The prompt word-cap test is 700 words (it rises to 900 in spec 05).
- When the loop gives up (too many steps, a refusal or a cut-off reply), the code escalates to a human itself, and the reply says so honestly.
- An upcoming monthly booking that's cancelled gets the first month back in full, whatever the timing (`kb-013` updated, dated 2026-10-01).
- Three kinds of "can't help": parking requests the agent can't handle are escalated; off-topic questions get a polite decline and no escalation; manipulation attempts are declined.

---

## Part D: wrap up (Should, about 5 min)

- Run `uv run pytest -q`.
- Rebuild the database (`uv run python -m data.seed --reset`) and verify whether the fingerprint is still `babd493870e3`.
- Commit ("Spec 04b: monthly cancellation rule, kb-013, handover note") and push.
- Suggest three `LOG.md` lines.

---

## Acceptance criteria

- [ ] An upcoming monthly booking cancelled under 24 hours before its start gets a full refund, proven by a test.
- [ ] `kb-013`, the domain brief and the tool agree on the monthly rule.
- [ ] `kb-013` is dated 2026-10-01; no other article date changed; `kb-015` is untouched.
- [ ] The handover starts with an accurate "Since this was written" note.
- [ ] All tests pass and the data fingerprint is unchanged.

## Out of scope

Help-centre search and the prompt-cap change (both spec 05), any change to the seed data.
