# Spec 01 (Monday): repo setup, domain brief and help centre

**Time box:** about 2 hours. **No API calls today.**
**Outcome:** a repo on GitHub with the project skeleton, a short domain brief on how JustPark works, and 30–40 help-centre-style articles, including two deliberate traps.

Read `CLAUDE.md` first and follow its working style throughout. In particular: everything here is an **unofficial prototype**. Write every article in your own words, invent the policies and numbers, and never copy text from JustPark's website or help centre.

---

## Pre-flight: verify, don't assume

1. Verify whether this folder is empty or already a repo. If files exist, list them and ask George before changing anything.
2. Verify whether `CLAUDE.md` is in the repo root. If not, stop and ask George for it.
3. Verify whether `uv` is installed. If it's missing, ask George before installing it with the official installer. Then verify whether Python 3.11 or newer is available; if not, ask George, then run `uv python install 3.12` and pin the project to it.
4. Verify whether git has `user.name` and `user.email` set, and whether a GitHub remote exists. If there's no remote, ask George for the repo URL (suggested name: `justpark-support-agent`).

---

## Part A: repo skeleton (Must, about 20 min)

1. Initialise the project with `uv`. Add dependencies now so later days don't need setup: `anthropic`, `python-dotenv`, `rich`, `pytest`.
2. Create the folders listed in `CLAUDE.md`, with a `.gitkeep` in any empty one.
3. `.gitignore`: `.env`, `.venv/`, `__pycache__/`, `data/*.db`, `logs/`.
4. `.env.example` containing `ANTHROPIC_API_KEY=` (empty).
5. `LOG.md` with a short template:
   ```
   ## YYYY-MM-DD
   - Worked:
   - Broke:
   - Next:
   ```
6. `README.md` with a title and this line: "Unofficial prototype, not affiliated with JustPark. All data is synthetic."
7. Commit ("Project skeleton") and push.
8. **Explain to George:** what each folder is for, in 3–5 sentences.

---

## Part B: domain brief (Must, about 15 min; George leads)

George worked at JustPark, so he's the expert today. Ask him these five questions **one at a time**, offering a sensible default for each so he can just say "yes":

1. **Users:** drivers (main focus) and space owners (questions answered from the help centre only). Anyone else?
2. **Booking types:** hourly and daily reservations, monthly bookings, and drive-up pay-on-arrival. Anything to add, such as event, airport or EV-charging parking?
3. **Top reasons drivers get in touch:** suggest can't get in (barrier, code, ANPR); space occupied or car park full; cancel or change a booking; refunds; wrong number plate; parking fines (PCNs); monthly bookings; receipts. Ask George to reorder by how common he thinks each is, and to add any that are missing. These are his estimates, so label them that way.
4. **Tone of voice:** default "friendly, clear, calm, never blaming the driver".
5. **This week's scope:** default "drivers only for actions; owners get help-centre answers and escalation".

Then write `notes/domain-brief.md` (about one page) from his answers. Mark it clearly as based on public information and George's own estimates.

---

## Part C: help-centre articles (Must, about 60 min)

Write 30–40 markdown articles in `kb/`. Each is single-topic, 150–400 words, written in the friendly, calm voice from the brief, with this front matter:

```yaml
---
doc_id: kb-001
title: What to do if your space is occupied
category: access
audience: driver
last_updated: 2026-08-14
---
```

Allowed categories: `bookings`, `cancellations`, `refunds`, `access`, `monthly`, `vehicles`, `payments`, `ev_charging`, `pcns`, `events`, `space_owners`, `account`, `safety`. `audience` is `driver`, `space_owner` or `both`.

**Suggested coverage** (grouped like the public help centre, but every word your own)

| Category | Articles | Topics |
| --- | --- | --- |
| bookings | 4 | how booking works, is my space reserved, can't find my booking, extending a booking |
| cancellations | 3 | cancelling a reservation, cancelling a monthly booking, what happens if the owner cancels |
| refunds | 3 | refund timelines, refunds when you couldn't park, partial refunds |
| access | 5 | ANPR barriers, access codes and keys, space occupied, car park full, finding the space on arrival |
| monthly | 3 | how monthly parking works, billing dates, changing a monthly booking |
| vehicles | 2 | changing your number plate, multiple vehicles |
| payments | 3 | fees, receipts and VAT invoices, account credit |
| ev_charging | 2 | finding EV spaces, charger not working |
| pcns | 2 | received a parking fine (PCN), how to appeal with your booking |
| events | 2 | stadium and event parking, airport parking |
| space_owners | 4 | listing a space, setting prices, payouts, a driver can't access my space |
| account | 2 | logging in, changing email or phone |
| safety | 1 | locked in a car park or feeling unsafe: call 999 if anyone is in danger, then contact support for urgent help |

**Current illustrative policy facts (keep these consistent across all articles)**

- Reservations: full refund if cancelled 24 hours or more before the start; 50% refund under 24 hours; no cancellation once the booking has started.
- Monthly: cancel any time; the booking ends at the next billing date; no partial refunds.
- If a driver can't park because the space is occupied, blocked or inaccessible: follow the access steps first, then contact support. A refund is usually offered; larger refunds are reviewed by the team within 1 working day.
- Refunds go back to the original payment method within up to 10 working days.
- Number plates can be changed on upcoming and active bookings, not completed ones.
- Parking fines: support can provide booking evidence to help an appeal but can't cancel a fine.

**The two deliberate traps**

1. **Outdated policy:** an older cancellation article (`last_updated` about a year earlier) saying free cancellation is allowed up to **1 hour** before the start. Do not mark it as outdated inside the article itself.
2. **Overlap:** two articles in different categories, "What to do if your space is occupied" (`access`) and "Refunds when you couldn't park" (`refunds`), that answer the same situation in different words, with consistent facts.

Record both in `notes/kb-traps.md`: the doc IDs, what conflicts or overlaps, and what the correct answer is.

**Process:** draft in batches of about 8 articles. After each batch, show George the titles and one full sample article, and let him edit or approve before continuing. His sense of what drivers actually ask, and how, is the point of today.

Finally, write `notes/kb-index.md`: a table of every article (doc ID, title, category, audience, last updated).

---

## Part D: check and wrap up (Must, about 10 min)

1. Add `tests/test_kb.py`. It checks that every file in `kb/` has front matter with all five fields, that `category` and `audience` are in the allowed lists, that `doc_id`s are unique, that `last_updated` is a valid date, and that the article count is between 30 and 40.
2. Run `uv run pytest` and show the result.
3. Commit ("Domain brief and help-centre articles") and push.
4. Suggest three lines for `LOG.md`.

---

## Acceptance criteria

- [ ] Repo skeleton matches `CLAUDE.md` and is on GitHub; the README carries the unofficial-prototype line.
- [ ] `notes/domain-brief.md` exists and George has approved it.
- [ ] `kb/` has 30–40 original articles with valid front matter; `tests/test_kb.py` passes.
- [ ] Both traps exist and are documented in `notes/kb-traps.md`.

## Questions George will ask you; answer briefly and plainly

- Why should the knowledge base be short single-topic articles rather than one long policy file?
- What does the outdated cancellation article test, and how could the agent get it wrong?

## Out of scope today

Any API calls, any agent code, embeddings or search.
