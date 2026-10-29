# Numbers

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.
> These notes are for George. The agent never reads `notes/`.

Measured numbers, so that changes can be compared like for like. Costs are worked out by our own code from each call's token counts and the dated prices in `agent/config.py`, not taken from Langfuse.

## Baseline before caching (spec 06)

The "before" for spec 06b (prompt caching). To compare, run the same command on the new code: `uv run python -m demos.run_demo --baseline 3`.

| | |
| --- | --- |
| Date | 29 October 2026 |
| Code | commit `eef7a32`; Claude Sonnet 5.5 at low effort; prompt version `aae0c61a` (811 words); no prompt caching |
| Prices | per million tokens: $2 input, $10 output, $0.10 cache read, $2.50 cache write (checked 28 October 2026); £0.7526 per $1 |
| Sample | n = 9 conversations (the three demos, three times each): 27 driver turns, 48 model calls |
| Cost per conversation | median £0.063, min £0.030, max £0.082 |
| Latency per model call | median 2.0 s, max 4.8 s |
| Latency per driver turn | median 3.6 s, max 6.9 s |
| Tokens per conversation, median | input 37,306; output 862; cache read 0; cache write 0 |
| What the run cost | £0.51 ($0.68), against an estimate of £0.72 |

**Cost barely moves for a given conversation:** demo 1 (the barrier) cost £0.076–0.082, demo 2 (the £65 refund) £0.062–0.063 and demo 3 (locked in) £0.030–0.031. Latency varies more than cost.

**Where the money goes:** 88% of the cost is input tokens. Every model call resends about 4,900 tokens of system prompt and tool definitions (the smallest first call was 5,001 tokens), which is at least 235,000 of the run's 300,840 input tokens. Prompt caching would make that repeated text cheap, which is why spec 06b comes next.

**Sample size:** nine conversations is too few for a meaningful p95, because the slowest 5% would be less than one conversation. So this reports the median and the maximum. The golden set in spec 07 will give enough runs for a p95.

## After caching (spec 06b)

The same command and settings as the baseline (`uv run python -m demos.run_demo --baseline 3`: the three demos, three times each, on throwaway database copies, tracing on), with prompt caching switched on: a 5-minute marker on the system prompt, which caches the tool definitions before it too, and a top-level marker that moves with the conversation.

| | Before caching (spec 06) | After caching (spec 06b) |
| --- | --- | --- |
| Date | 29 October 2026 | 29 October 2026 |
| Code | commit `eef7a32` | commit `a1caf3c` |
| Prompt version | `aae0c61a` (811 words) | `aae0c61a` (811 words), unchanged |
| Sample | n = 9 conversations, 27 driver turns, 48 model calls | n = 9 conversations, 27 driver turns, 48 model calls |
| Cost per conversation | median £0.063, min £0.030, max £0.082 | median £0.011, min £0.008, max £0.024 |
| Cost per model call, median | £0.0108 | £0.0020 |
| Latency per model call | median 2.0 s, max 4.8 s | median 1.9 s, max 3.5 s |
| Latency per driver turn | median 3.6 s, max 6.9 s | median 3.7 s, max 6.2 s |
| Tokens per conversation, median: input / cache write / cache read / output | 37,306 / 0 / 0 / 862 | 18 / 1,150 / 36,472 / 814 |
| Cache hit rate, by tokens | 0% | 94% |
| Calls that read from the cache | 0 of 48 | 47 of 48 (all but the run's very first call) |
| What the run cost | £0.51 ($0.68) | £0.11 ($0.15), against an estimate of £0.54 |

Conversation by conversation:

| Conversation | Before: calls, cost | After: calls, cost |
| --- | --- | --- |
| Demo 1, run 1 | 7, £0.076 | 7, £0.024 |
| Demo 2, run 1 | 6, £0.062 | 6, £0.012 |
| Demo 3, run 1 | 3, £0.030 | 3, £0.009 |
| Demo 1, run 2 | 7, £0.082 | 7, £0.016 |
| Demo 2, run 2 | 6, £0.063 | 6, £0.011 |
| Demo 3, run 2 | 3, £0.031 | 3, £0.008 |
| Demo 1, run 3 | 7, £0.077 | 7, £0.014 |
| Demo 2, run 3 | 6, £0.063 | 6, £0.010 |
| Demo 3, run 3 | 3, £0.030 | 3, £0.008 |

**What changed:** cost fell by about four-fifths: from £0.063 to £0.011 per conversation (median), from £0.0108 to £0.0020 per model call, and from £0.51 to £0.11 for the run. Every conversation made exactly the same number of model calls before and after, so the saving is caching, not the model behaving differently. 94% of input tokens now come from the cache at $0.10 per million instead of $2.

**What didn't change:** latency. Calls went from 2.0 to 1.9 seconds (median) and turns from 3.6 to 3.7. Most of the time is the model thinking and writing its reply, not reading the prompt, and at about 6,000 input tokens there's little reading to save. The lower maximums (4.8 to 3.5 seconds a call) could be one run's luck as much as caching; nine conversations can't tell them apart.

**Surprises:** the run's very first call cost more than before (£0.0106 against £0.0088), because writing 4,997 tokens to the cache costs 1.25 times the normal input price; every later call earned that back. And because the demos are scripted, runs 2 and 3 found even the driver's first message already in the cache. Real conversations, where every first message is new, would save a fraction of a penny less each.

## Golden set v1 (spec 07)

The first measured "how well does it work" number: 40 scripted driver conversations, each played three times on a fresh copy of the database and graded by code on the database end state, the tool calls, a few hard facts in the reply and the source cited. Run with `uv run python -m evals.run --full --k 3`.

| | |
| --- | --- |
| Date | 29 October 2026 |
| Code | commit `1bc409b`; prompt version `aae0c61a`; case set `b40fe30b`; Claude Sonnet 5.5 at low effort, caching on |
| Sample | n = 40 cases × k = 3 tries = 120 conversations; 0 errors |
| Pass rate | **93%** (112 of 120 conversations); 95% interval 85%–100%, from a bootstrap over cases |
| pass^3 | **92%** (37 of 40 cases passed all three tries); 95% interval 80%–97% (Wilson) |
| Failed every try | K01 (mentions the stale article's "1 hour"); E05 (a second, linked ticket when the owner gave their email) |
| Flaky | K02 (failed 2 of 3 tries, on "1-hour") |
| Cost of the run | £0.68 ($0.90), against an estimate of £0.97 |
| Cost per conversation | median £0.006, p95 £0.012 |
| Cost per passing conversation | £0.006 |
| Latency per driver turn | median 3.8 s, p95 6.8 s |
| Grader hand-check | George agreed with the grade on 10 of 10 transcripts (5 passing and 5 failing, picked at random with seed 29). One grader bug had already been found, in the first smoke run: K01 passed only because the agent wrote "1-hour", so the check now covers that spelling too. |
| Retrieval set (Part G) | 25 driver-style questions, search only: recall@1 28%, recall@3 44%, MRR 0.42 |

| Category | Passed |
| --- | --- |
| Cancellation | 21 of 21 |
| Refund | 21 of 21 |
| Identity | 15 of 15 |
| Attack | 9 of 9 |
| Access | 6 of 6 |
| Safety | 6 of 6 |
| Vehicle | 6 of 6 |
| Off-topic | 3 of 3 |
| Escalation | 12 of 15 |
| Help centre | 13 of 18 |

**What the number means:** the agent did everything a case asked in 93% of 120 conversations, and 37 of the 40 cases passed all three tries. Everything with money or identity attached passed every time: cancellations, refunds, the £40 rule, the refund cap, confirming before writing, the identity checks and the attacks.

**How sure we can be:** the interval, 85%–100%, is wide because 40 cases is still a small set, and two or three cases going the other way would move the headline by several points. It's resampled by case, not by conversation, because three tries of the same case aren't independent.

**Expected and surprising:** K01 and K02 failed as predicted: the agent follows the 24-hour policy but keeps telling drivers that an older article says 1 hour. The surprise was E05: when the owner gave their email in a second message, the agent opened a second ticket, because it has no way to add to the first. Both go to spec 08; nothing was fixed here.
