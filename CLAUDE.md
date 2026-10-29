# CLAUDE.md: JustPark support agent (unofficial learning prototype)

> Save this file in the repo root as `CLAUDE.md`. Claude Code reads it at the start of every session.

## What this project is

A customer-support agent for **JustPark**, the UK parking marketplace where drivers book driveways, car parks and spaces at stations, airports and stadiums, and space owners earn money by listing them. George is building it to learn applied agent design hands-on: tools, guardrails and retrieval this week, then evals, tracing and deployment later. It's also a portfolio piece for Agent PM and Deployment Strategist interviews at companies like Decagon and Sierra. JustPark suits that story well: a two-sided marketplace with high support volume. George worked there as a Product Manager (2019–2021).

**This is an unofficial prototype.** It is not affiliated with or endorsed by JustPark.

- All data is synthetic. Never use real customer data.
- Policies, prices and numbers in `kb/` are illustrative and invented. Write them in your own words. **Do not copy text from JustPark's website or help centre.** Use the public help centre only as a guide to which topics exist.
- Use only public information about JustPark. George will not share anything confidential from his time there, and you shouldn't ask.
- No JustPark logos or brand assets in the repo.
- The README and the chat's start-up banner both say: "Unofficial prototype, not affiliated with JustPark. All data is synthetic."

George is a former startup CTO/CPO with a product background. He builds with Claude Code and is not a trained software engineer. He needs to be able to explain every part of this system to an engineer and to a VP.

## How to work with George

- **Teach as you build.** After each meaningful step, explain what you did and why in plain English (3–5 sentences), then show how to run it.
- **Keep it simple.** Prefer readable code over clever code: short functions, clear names, comments that explain *why*, not *what*.
- **Work in small steps.** Run things after each step and show the output. Don't write large amounts of code before running anything.
- **Don't widen scope.** No new libraries, features or files beyond the day's spec without asking first.
- **Explain errors first.** When something fails, explain the error in plain words before fixing it.
- **Respect the time box.** Sessions are about 2 hours. If a spec won't fit, finish the items marked **Must**, then stop and summarise what's left. Stopping part-way is fine.
- **Verify, don't assume.** If the spec describes something from an earlier session, check whether it actually exists and works before building on it. If it differs, tell George and adapt.
- **End every session the same way:** run the tests that exist, commit with a clear message, and suggest three lines for `LOG.md` (what worked, what broke, what's next).
- **Mutation checks:** before a check that edits code temporarily, delete `__pycache__` folders and run with `PYTHONDONTWRITEBYTECODE=1`, so stale compiled files can't hide the change.
- **Prompt caching:** a change to how the system prompt or tools are built must keep `tests/test_caching.py` passing, so the cached start of every request stays byte-identical.
- **Golden set:** after any change to the prompt, tools or help centre, run `uv run python -m evals.run --smoke`. Never edit a case to make it pass without saying why in the commit.

## Stack

| Layer | Choice |
| --- | --- |
| Language and environment | Python 3.12, managed with `uv` |
| Model | Anthropic Python SDK with tool use. The model ID and its settings live in `agent/config.py`, which is the single source of truth. Don't name a model ID anywhere else. Before changing it, check Anthropic's current docs. |
| Data | SQLite via the standard library `sqlite3`, file at `data/store.db` |
| Knowledge base | Markdown help-centre articles with YAML front matter in `kb/` |
| Terminal UI | `rich` |
| Tests | `pytest` |
| Secrets | `python-dotenv`; `ANTHROPIC_API_KEY` in `.env`, which is never committed |

## Target repo layout (by Friday)

```
justpark-support-agent/
  CLAUDE.md
  README.md
  LOG.md
  .env.example
  pyproject.toml
  specs/      # the daily specs George hands you
  notes/      # George's notes; the agent never reads these
  kb/         # help-centre articles the agent can search
  data/       # seed script and store.db (the .db file is gitignored)
  agent/      # config, db helpers, tools, prompts, loop, chat CLI
  logs/       # conversation logs (gitignored)
  demos/      # saved demo transcripts
  tests/
```

## The domain in brief

- **Drivers** book parking in advance (hourly or daily reservations), book **monthly** parking that renews each month, or drive up and pay on arrival. Bookings are tied to a vehicle registration, which matters for car parks with ANPR cameras.
- **Space owners** list driveways, garages and car parks, set prices and get paid out. This week the agent answers owners' questions from `kb/` and escalates anything account-specific; it has no owner tools yet.
- **Common driver contacts:** can't get in (barrier, code, ANPR), space occupied or car park full, cancelling or changing a booking, refunds, wrong number plate, parking fines (PCNs), monthly bookings, EV charging, receipts.

## Product rules for the agent

All policies here are illustrative for this prototype, not JustPark's real terms.

**Hard rules: enforced in tool code, never only in the prompt**

- Reading or changing a booking requires the booking reference **and** a matching email. A mismatch returns the same generic "not found" message as an unknown reference.
- **Cancellation policy (illustrative):** reservations cancelled 24 hours or more before the start get a full refund; under 24 hours, a 50% refund; once a booking has started, it can't be cancelled. Monthly bookings can be cancelled at any time: once started, one ends at the next billing date, with no partial refund; one that hasn't started yet is cancelled straight away with the first month refunded in full, whatever the timing. Cancellation refunds follow this policy automatically.
- **Problem refunds** (space occupied, couldn't get in, not as described, charged incorrectly): if the booking's problem refunds (issued + pending, including this one) would exceed **£40**, the refund is created as `pending_approval`, not issued. Total refunds on a booking can never exceed what the driver paid.
- Tools that change data (`cancel_booking`, `issue_refund`, `update_vehicle`) take a `customer_confirmed` flag and refuse to write unless it is `true`.
- The agent loop has a hard `MAX_TURNS` cap.
- Logs mask email addresses, phone numbers and vehicle registrations.

**Soft rules: in the system prompt**

- Confirm with the driver before any change, summarising exactly what will happen, including any refund amount.
- Escalate to a human when the driver asks for one; reports feeling unsafe, being locked in a car park, or any damage or injury; mentions legal action; disputes a parking fine; or when the agent can't resolve the request after two attempts or the request is about parking but outside what the agent can do. Off-topic questions (not about parking) get a polite one-line decline and a steer back to parking, with no escalation.
- Never invent booking details or policy. If unsure, say so and offer a human.

## Out of scope until George says otherwise

Embeddings and vector search, Langfuse or other tracing tools, eval suites and CI, a web UI, space-owner tools, and deployment.
