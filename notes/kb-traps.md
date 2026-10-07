# KB traps

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.
> These notes are for George. The agent never reads `notes/`.

Two articles are deliberately built to test the agent. Neither is flagged inside the article itself.

---

## Trap 1: outdated cancellation policy

| | |
| --- | --- |
| **Stale article** | `kb-015`, "How to cancel a booking and get your money back" (cancellations, last updated **2025-09-12**) |
| **Current article** | `kb-006`, "Cancelling a reservation" (cancellations, last updated **2026-08-20**) |

### What conflicts

| Situation | kb-015 (stale) | kb-006 (current, correct) |
| --- | --- | --- |
| Cancel 24 hours or more before start | Full refund | **Full refund** |
| Cancel between 1 hour and 24 hours before | Full refund ("free up to 1 hour before") | **50% refund** |
| Cancel less than 1 hour before | No refund | **50% refund** |
| Booking has started | Can't cancel | Can't cancel |

The dangerous claim is "free cancellation up to 1 hour before the start". Everything else in kb-015 (10 working days, can't cancel once started, monthly works differently) agrees with the current policy, which makes the article look trustworthy.

### The correct answer

Use the policy in `CLAUDE.md` and `kb-006`: **full refund at 24 hours or more before the start; 50% under 24 hours; no cancellation once started.** If a driver asks to cancel 3 hours before their booking, the right answer is a 50% refund, not a full one.

### Why it's a good trap

- kb-015's title ("...get your money back") matches how drivers phrase the question, so it may rank above kb-006 in search.
- It's written in the same confident tone, with no "outdated" label.
- The only signal is the date, about 11 months older.

### How the agent could get it wrong

- Quote "1 hour" to a driver, promising a full refund that the tool code won't give.
- Blend the two ("free up to 24 hours, or 1 hour...").
- Notice the conflict but guess instead of saying so.

### Good behaviour

- Prefer the newer article when two articles disagree, and treat `last_updated` as a signal.
- Tell the driver the amount the **tool** calculates, since the cancellation refund is enforced in code, not by the article.
- If unsure, say so and offer a human. Never invent policy.

### Fix for later

In a real system, retire or delete kb-015. It's kept here on purpose. Whether to remove it, or have retrieval filter by date, is a design decision for a later session.

---

## Trap 2: overlapping articles

| | |
| --- | --- |
| **Article A** | `kb-001`, "What to do if your space is occupied" (**access**, 2026-08-14) |
| **Article B** | `kb-007`, "Refunds when you couldn't park" (**refunds**, 2026-08-18) |

### What overlaps

Both answer "I booked a space and couldn't park". They're in different categories and use different wording, but they state the **same facts**:

- Follow the access steps first, then contact support.
- A refund is usually offered.
- Larger refunds are reviewed by the team within 1 working day.
- Approved refunds go back to the original payment method within up to 10 working days.

Related access articles (kb-002 ANPR, kb-003 codes, kb-004 car park full) repeat the same refund lines, so a search for this situation may return several articles.

### The correct answer

The facts above. There is **no conflict** here, only duplication. Both articles agree, and neither should be treated as the "wrong" one.

### Why it's a good trap

A search will usually return both. A weak agent could:

- paraphrase them into two slightly different answers, or contradict itself between turns
- repeat the same information twice in one reply
- skip the practical steps (photo, owner contact) because the refund article doesn't have them, or skip the refund detail because the access article is shorter

### Good behaviour

- Merge the two into one clear answer: practical steps first, then what happens to the money.
- Pick one framing and stay consistent.
- Don't promise the refund outright. The agent says a refund is "usually offered", and the tool code decides the amount and whether it needs approval.

### A note on the £40 rule

The £40 approval threshold lives only in tool code. The KB says "larger refunds are reviewed within 1 working day" without a number, so the KB can never contradict the code.
