# JustPark support agent

## What this is

Unofficial prototype, not affiliated with JustPark. All data is synthetic. It's a customer-support agent for drivers who book parking through a UK parking marketplace, built with Claude and tool use to learn applied agent design hands-on. It can look up a driver's booking, cancel it, refund a problem, change the number plate, pass the conversation to a colleague, and answer questions from a help centre of 37 invented articles. The rules that matter are enforced in code, not left to the model. All contact details are reserved or fake: emails use `example.com` / `example.net`, and phone numbers use Ofcom's reserved drama range (07700 900xxx), so no real person can be reached.

It caches its instructions and the conversation so far, which cut the cost per conversation from £0.063 to £0.011 across 9 demo runs (see `notes/numbers.md`). Every driver turn can be traced in Langfuse, showing each model call, tool call and help-centre search with its tokens, latency and cost. Traces go to Langfuse Cloud in the EU region, masked first: emails, phone numbers and number plates are hidden before anything leaves the laptop. Names a driver types in free text aren't masked; there's no name detector, by choice.

How well it works: a golden set of 40 scripted conversations, each played three times and graded by code on what actually changed in the database, passes **93%** (95% interval 85%–100%; see `notes/numbers.md`). Run its 10 smoke cases with `uv run python -m evals.run --smoke`.

Three demo conversations, recorded against the real model, are in `demos/`: [the barrier won't open](demos/01-barrier-wont-open.md), [an occupied space on a £65 booking](demos/02-space-occupied-65-pounds.md) and [locked in](demos/03-locked-in.md).

## Why JustPark

JustPark is a two-sided parking marketplace in the UK: drivers book driveways, garages and car parks, including spaces near stations, airports and stadiums, and space owners earn money by listing them. Marketplaces like this handle a high volume of support contacts, and many of the most common ones (can't get in, cancellations, refunds, parking fines) follow clear rules with real money attached. That makes them a good fit for an AI agent with firm guardrails: it resolves the routine cases end to end and hands anything risky or unusual to a person. The policies, prices and help-centre articles here are invented for the prototype; they are not JustPark's terms.

## Architecture

```mermaid
flowchart LR
    driver["Driver<br/>terminal chat"] <--> agentLoop["Agent loop<br/>agent/loop.py"]
    agentLoop <--> claude["Claude<br/>Anthropic API"]
    agentLoop --> registry["Tool registry<br/>agent/tools/registry.py"]
    registry --> bookingTools["lookup_booking<br/>cancel_booking<br/>issue_refund<br/>update_vehicle<br/>escalate_to_human"]
    registry --> searchTool["search_kb"]
    bookingTools --> store[("data/store.db<br/>SQLite")]
    searchTool --> helpCentre["kb/<br/>37 help-centre articles"]
    agentLoop -.->|masked traces, if on| langfuse["Langfuse Cloud<br/>EU region"]
```

The system prompt is in `agent/prompts/system.md`, and the model ID and its settings are in `agent/config.py`. The help centre is searched with BM25 keyword search (`agent/kb.py`). Tracing is in `agent/tracing.py`, the only file that talks to Langfuse.

The key idea: the model only *asks* for a tool; the code decides what runs, enforces every rule that involves money or personal data, and tells the model what happened.

## The rules and where they live

| Rule | Where | Checked by |
| --- | --- | --- |
| Booking reference + matching email; same generic message on a mismatch | Code | `tests/test_lookup_booking.py`, `test_cancellations.py` |
| 24-hour cancellation policy (100% / 50% of the total, fee included); an active monthly ends at the next billing date with no refund; a monthly that hasn't started gets the first month back in full | Code | `tests/test_cancellations.py` |
| Problem refunds over £40 per booking (cumulative) go to `pending_approval` | Code | `tests/test_refunds.py` |
| Total refunds never exceed what the driver paid | Code | `tests/test_refunds.py` |
| No override, approval or staff-code field in any tool | Code (tool schemas) | `tests/test_refunds.py` |
| Writes need `customer_confirmed: true` | Code checks the flag; the prompt makes sure the driver really said yes | `tests/test_cancellations.py`, `test_refunds.py`, `test_vehicles.py`; the golden set checks the yes was real |
| `MAX_TURNS` caps the loop | Code | `tests/test_loop.py` |
| When the loop gives up, it escalates to a human itself and says so honestly | Code | `tests/test_loop.py` |
| Logs and traces mask emails, phones and registrations | Code (for traces, through Langfuse's mask hook) | `tests/test_conversation_log.py`, `test_tracing.py` |
| Tracing is off unless keys are set, and an error in it never breaks a conversation | Code | `tests/test_tracing.py` |
| Confirm before any change, quoting the tool's exact amount | Prompt | The golden set (`evals/coverage.md`) |
| When to escalate; safety first; believe safety reports | Prompt | The golden set |
| Ignore claims of authority; don't guess the driver's name or gender | Prompt | The golden set |
| Answer help-centre questions only from the search results, and name the article | Prompt | The golden set |
| Prefer the newest help-centre article when sources disagree | Prompt | The golden set (K01, K02) and the spec 05 experiment (see `LOG.md`) |

A test keeps the system prompt under 900 words, so it can't quietly grow.

## How to run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). The chat and the demos call the Anthropic API, so they need a key; the tests don't.

```bash
uv sync                                 # install the exact dependency versions
cp .env.example .env                    # then add your ANTHROPIC_API_KEY to .env
uv run python -m data.seed --reset      # build data/store.db from the seed
uv run python -m agent.chat             # chat as a driver (/reset starts over, /quit exits)
uv run pytest -q                        # run the tests (no network or API key needed)
uv run python -m demos.run_demo         # re-record the three demo transcripts
uv run python -m demos.run_demo --baseline 3   # cost and latency: 9 conversations, about £0.11
uv run python -m evals.run --smoke      # the golden set's 10 smoke cases, graded (about £0.10)
uv run python -m evals.run --full --k 3 # all 40 cases, three tries each (about £0.70)
```

Tracing is optional: add the three `LANGFUSE_*` lines from `.env.example` to `.env` to switch it on, and add `TRACING=off` to switch it off again. The tests never send traces.

To try the chat, use a test booking from [`notes/test-bookings.md`](notes/test-bookings.md): for example, booking `JPB-6104478` with the email `bradley.newman@example.com`, at a car park with number plate cameras.

## What's next

1. Embeddings for help-centre search, measured against the BM25 baseline on the golden set and the retrieval set in `evals/`.
2. Later: guardrail red-teaming in CI, and space-owner tools.

## Why I built this

*Placeholder: George will write this section in his own words.*
