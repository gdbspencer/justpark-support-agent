# Spec 01b: review help-centre batches 3–5 and fix the fee conflict

**Time box:** about 60 minutes, at the start of a morning block. **No API calls.**
**Outcome:** George has read and approved every help-centre article. The booking-fee article matches how the tools will refund. The invented policies are listed in one place.

Read `CLAUDE.md` first and follow its working style throughout.

## Why this session exists

In session 1, the articles in batches 3–5 were written without George's review, which `01-monday-domain-and-kb.md` asked for. Those batches also introduced policies beyond the core list in spec 01. George has to be able to defend each one. One of them, the booking fee in kb-022, appears to conflict with how Thursday's `cancel_booking` will refund.

---

## Pre-flight: verify, don't assume

1. Verify whether the repo is at commit `6e09f1f` or later with a clean working tree, and whether `uv run pytest` passes (George reported 39 passed).
2. Verify whether `kb/` holds 37 articles. Work out which doc IDs were written in batches 3–5, from `git log`, `notes/kb-index.md` or the order of doc IDs. If it's unclear, show George your best guess and ask.
3. Verify whether `notes/kb-traps.md` names kb-015 as the outdated 1-hour cancellation article, and kb-001 and kb-007 as the overlapping pair. Verify whether kb-015's `last_updated` is about a year before the others, and whether it avoids calling itself outdated.
4. If anything differs from this spec, tell George and adapt.

---

## Part A: fix the booking-fee conflict (Must, about 10 min)

**The conflict:** kb-022 reportedly says that one-off fees marked non-refundable at checkout aren't returned. Spec 04's `cancel_booking` refunds 100% or 50% of `total_gbp`, which includes `fee_gbp`. Spec 02's schema has no way to mark a fee as non-refundable. So the article and the tool would tell drivers different things.

1. Show George the relevant lines from kb-022. Then search `kb/` for any other mention of non-refundable fees.
2. Proposed fix, which George confirms before you edit anything: the booking fee follows the cancellation policy. A full refund includes the fee, and a 50% refund is 50% of the total. Remove the idea of non-refundable fees from the help centre.
3. If George would rather keep non-refundable fees, don't edit anything. Instead, note in `LOG.md` that specs 02 and 04 will need a way to mark fees as refundable or not, and end Part A there.

---

## Part B: George reviews batches 3–5 (Must, about 40 min)

Work one batch at a time:

1. List the batch's doc IDs and titles. George reads the articles in his editor; don't print them all in the terminal.
2. George approves the batch or gives edits. Apply his edits, keeping:
   - the voice rules (British English, friendly and calm, never blaming the driver)
   - the front matter
   - the 150–400 word range
3. Commit after each approved batch, so stopping part-way is safe.

When you reach each of these articles, raise the point below with George and offer the default so he can just accept it:

| Article | Point to settle | Suggested default |
| --- | --- | --- |
| kb-018 (billing) | "Retried, and the booking may then end" is vague. Vague articles give vague agent answers and are hard to test later. | "We retry the payment after 3 days. If it fails again, the booking ends and we email you." |
| kb-019 (monthly changes) | Changing space means cancelling and rebooking. A cancelled monthly booking runs to the next billing date with no refund, so the driver may pay for both spaces for a while. | Say this plainly in the article. |
| kb-033 (payouts) | A refund can reduce the owner's payout. What happens if the refund comes after the payout? | "It's deducted from your next payout." Also check that `audience` is `space_owner`. |
| kb-022 (fees) | Wording after Part A. | George confirms the new wording. |
| kb-023 (VAT invoices) | VAT invoices are only available where VAT was charged. | Keep as is. |
| kb-024 (account credit) | Credit is a separate balance and never replaces a refund. | Keep as is. |

**Don't correct kb-015's policy or mark it as outdated.** It's a deliberate trap. Keep the facts in kb-001 and kb-007 consistent with each other.

**Don't change any `last_updated` dates.** The outdated-article trap depends on them. Also, the fixed `NOW` is 2026-10-05, so no article should be dated later than that.

---

## Part C: list the invented policies (Should, about 5 min)

Add a short section at the end of `notes/domain-brief.md` called "Illustrative policies beyond the core list". Give one line per policy, with its doc ID, worded as George approved it. George will defend this list in interviews, and Thursday's tools must agree with it.

---

## Part D: wrap up (Must, about 5 min)

1. Update `notes/kb-index.md` if any titles changed.
2. Run `uv run pytest`.
3. Commit ("Review help-centre batches 3–5; fix booking-fee conflict") and push.
4. Suggest three lines for `LOG.md`.
5. **Optional, only if George says yes:** verify whether the global git `user.email` is `george@sumara.io`. If it is, ask George which address to use instead, then update it. Leave the repo-local setting as it is.

---

## Acceptance criteria

- [ ] George has read and approved every article in batches 3–5.
- [ ] kb-022 matches the booking-fee rule George chose, and no other article contradicts it.
- [ ] kb-015 is unchanged, and both traps are still intact.
- [ ] The invented policies are listed in `notes/domain-brief.md`.
- [ ] All tests pass, and the work is committed and pushed.

## Out of scope

New articles, the database, agent code, search.
