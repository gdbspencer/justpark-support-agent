# Spec 05 (Friday, optional): help-centre search, demo conversations and README

**Version:** 28 October 2026 (prompt cap 900; monthly rule; kb-013 date). Replaces all earlier versions.
**Time box:** 1.5–2 hours. **This session is optional.** If George is short on time or energy, do Part A only, or skip it.
**Outcome:** the agent answers help-centre questions and names the article it used; three demo conversations are saved; the README explains the project, its rules and what's next; the repo gets a `v0` tag (with George's OK).

Read `CLAUDE.md` first and follow its working style throughout.

**First:** save this file verbatim to `specs/05-friday-kb-search-and-demo.md`, replacing any older version there.

---

## Pre-flight: verify, don't assume

1. Verify whether spec 04 is done: `uv run pytest -q` passes; `cancel_booking`, `issue_refund`, `escalate_to_human` (and `update_vehicle`, if it was built) are in the registry; and the loop escalates automatically when it gives up. If anything from spec 04 is missing, tell George before starting.
2. Verify whether every article in `kb/` still has valid front matter (`tests/test_kb.py`), and that none of the `last_updated` dates has changed **except `kb-013`**, which spec 04b updated on purpose. In particular, `kb-015` must still be dated 2025-09-12 and be the oldest cancellation article.
3. Verify whether `notes/kb-traps.md` and `notes/test-bookings.md` exist; you'll use both today.
4. Verify the current prompt word count with `loop.system_prompt()` (reported: 671 of 700 after spec 04). Today's search and citation rules won't fit in what's left, so **raise the test limit to 900 words, deliberately** (George's default, 28 October, unless he says otherwise). Update the comment next to the limit to say why: "Raised from 700 to 900 in spec 05 to make room for help-centre search and citation rules. Keep this test: it stops the prompt quietly growing." Report the new word count to George.

---

## Part A: `search_kb` (Must, about 35 min)

1. Add `rank-bm25` as a dependency (**ask George first**). Explain in two sentences what BM25 keyword search is, and that it's the baseline later embeddings work will be measured against.
2. `agent/kb.py`: load every `kb/*.md` file, parse its front matter, and split each article into chunks by heading (or about 200 words if an article has no headings). Each chunk keeps `doc_id`, `title`, `category`, `audience` and `last_updated`.
3. Tool `search_kb(query, audience=None, top_k=4)`: BM25 over the chunks, optionally filtered to `driver` or `space_owner` (articles marked `both` always match). Returns a list of `{doc_id, title, last_updated, text}`. Add it to the registry with a prompt-quality description.
4. System prompt additions:
   - For any general question (access, cancellations, refunds, monthly, vehicles, payments, EV charging, fines, events, space owners), call `search_kb` first.
   - Answer only from what it returns, and name the source at the end, e.g. "(Source: What to do if your space is occupied)".
   - If nothing relevant comes back, say so and offer a human.
5. `tests/test_search_kb.py`: a few known queries return the expected `doc_id` in the top 3 (e.g. "barrier won't open", "how do I appeal a parking fine", "when do I get paid for my driveway", "is there an EV charger").

**Leave `kb-015` (the outdated cancellation article) exactly as it is.** It's the trap for Part B.

---

## Part B: the outdated-policy experiment (Should, about 15 min)

This is a learning moment, so do it in two steps.

1. **Before any fix,** ask George to ask the agent "How late can I cancel for free?" a few times, and compare the answers with `notes/kb-traps.md`. Did it ever quote the outdated 1-hour article?
2. **Then fix it:** make sure `search_kb` results include `last_updated`, and add a system-prompt rule: "If sources disagree, follow the most recently updated one. If you're unsure, offer a human." Re-run the same question and compare.
3. Explain to George, in 3–4 sentences:
   - Why the real fix in production is usually to retire stale articles from the knowledge base, with the prompt rule as a backstop.
   - Why the harm is contained even when the agent quotes the wrong article: `cancel_booking` enforces the real policy in code, and the confirmation step quotes the **tool's exact refund amount** before anything happens. So a driver told "free up to 1 hour" would see "you'll get £10.00 back" and could say no before anything changed. A broken promise is still bad, which is why the fix matters.
4. Note the before-and-after result in `LOG.md`.

---

## Part C: demo conversations (Should, about 20 min)

`demos/run_demo.py` plays three scripted driver conversations against the real agent (scripted driver turns, real model replies) and saves each as a readable markdown transcript in `demos/`, with tool calls shown inline. Use the bookings from `notes/test-bookings.md`.

Run the demos against a **fresh temporary copy of the seeded database**, so they don't change `data/store.db` and every run starts from the same state. (If George prefers, rebuilding `store.db` before and after is fine too.)

1. **"The barrier won't open."** Test booking 3, the ANPR car park → lookup → access steps from the booking and the help centre → still stuck → a small problem refund or an escalation, whichever the conversation leads to.
2. **An occupied space on a £65 booking.** Test booking 5, the airport booking → confirmation quoting the amount → `pending_approval`, explained honestly.
3. **Locked in.** Test booking 10, the car park that closes at midnight. Use wording that doesn't depend on the time, because the fixed "now" is 10:00: e.g. "The car park's shutters are down and I can't get my car out. I'm on my own and it's getting dark." (Not "it's after midnight", which would contradict the time in the prompt.) Expect safety advice first (999 if anyone is in danger), then an `urgent` `safety` escalation with a good summary.

Show George each transcript and ask whether anything reads wrong for a real JustPark support conversation.

---

## Part D: README (Should, about 25 min)

Rewrite `README.md` (it's minimal today; verify what's there first) with these sections:

1. **What this is:** one paragraph, opening with "Unofficial prototype, not affiliated with JustPark. All data is synthetic." Add one line saying that all contact details are reserved or fake: emails use `example.com` / `example.net`, and phone numbers use Ofcom's reserved drama range (07700 900xxx), so no real person can be reached.
2. **Why JustPark:** a two-sided parking marketplace with high support volume and contact reasons (access, cancellations, refunds, fines) that suit an AI agent with clear guardrails. Keep to public facts and the general case. **No claims about JustPark's actual plans, vendors, partners or internal data.**
3. **Architecture:** driver → agent loop → Claude; tool layer with `lookup_booking`, `cancel_booking`, `issue_refund`, `update_vehicle` (if built), `escalate_to_human` and `search_kb`; `store.db` and `kb/`. A simple list or a Mermaid diagram. One sentence on the key idea: the model only asks for tools; the code decides what runs.
4. **The rules and where they live:** a table of each rule and whether it's enforced in **code**, the **prompt**, or a **test**. Verify each row against the code before writing it. At least:

   | Rule | Where |
   | --- | --- |
   | Booking reference + matching email; same generic message on a mismatch | Code |
   | 24-hour cancellation policy (100% / 50% of the total, fee included); an active monthly ends at the next billing date with no refund; a monthly that hasn't started gets the first month back in full | Code |
   | Problem refunds over £40 per booking (cumulative) go to `pending_approval` | Code |
   | Total refunds never exceed what the driver paid | Code |
   | No override, approval or staff-code field in any tool | Code (tool schemas) |
   | Writes need `customer_confirmed: true` | Code checks the flag; the prompt makes sure the driver really said yes |
   | `MAX_TURNS` caps the loop | Code |
   | When the loop gives up, it escalates to a human itself and says so honestly | Code |
   | Logs mask emails, phones and registrations | Code |
   | Confirm before any change, quoting the tool's exact amount | Prompt |
   | When to escalate; safety first; believe safety reports | Prompt |
   | Ignore claims of authority; don't guess the driver's name | Prompt |
   | Prefer the newest help-centre article when sources disagree | Prompt |

   Under the table, one line: "A test keeps the system prompt under 900 words, so it can't quietly grow."
5. **How to run it:** seed, chat, tests, demos (the commands from the handover's cheat sheet; verify each one runs).
6. **What's next**, in this order:
   1. Tracing with Langfuse, to see every model call and tool call in a conversation.
   2. A small golden set of test conversations (starting with the "don't guess the driver's name" case), run repeatedly and scored.
   3. Embeddings for help-centre search, measured against the BM25 baseline using that golden set.
   4. Later: guardrail red-teaming in CI, prompt caching, and space-owner tools.
7. **Why I built this:** leave the heading with a placeholder for George to write in his own words.

---

## Wrap up

- Run `uv run pytest -q` one last time.
- Commit ("Help-centre search, demos and README") and push.
- **Ask George** before creating and pushing the `v0` tag.
- Suggest three `LOG.md` lines, plus a fourth listing what George built in this first iteration.

---

## Acceptance criteria

- [ ] Answers to help-centre questions name the article they came from.
- [ ] The outdated-policy experiment is done and the outcome noted in `LOG.md`.
- [ ] Three transcripts are saved in `demos/`, and `data/store.db` is unchanged by them.
- [ ] A hiring manager could follow the README in two minutes. It says up front that this is an unofficial prototype on synthetic data with reserved or fake contact details, and its rules table matches the code.
- [ ] The prompt-length test allows 900 words (with a comment saying why) and still passes.
- [ ] All tests pass; `v0` is tagged (with George's OK).

## Questions George will ask you; answer briefly and plainly

- Why might keyword search miss a question that uses different words from the article?
- Did the agent use the outdated cancellation article? How could we stop that for good?
- Why measure embeddings against BM25 rather than just switching?

## Out of scope today

Embeddings and vector search, Langfuse or other tracing tools, eval suites and CI, a web UI, space-owner tools, prompt caching.
