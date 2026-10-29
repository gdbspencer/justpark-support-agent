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
