# Spec 06b: prompt caching, measured before and after

**Version:** 29 October 2026.
**Time box:** about 1.5–2 hours. Parts A–D are **Must**; Part E is **Should**.
**Outcome:** the system prompt and tool definitions (about 4,900 tokens, resent on every model call) are cached, and so is the growing conversation. You rerun the spec 06 baseline with the same settings and end with a before/after table for cost, latency and cache hit rate in `notes/numbers.md`. No change to what the agent says or does.

Read `CLAUDE.md` first and follow its working style throughout. All data is synthetic; this is an unofficial prototype.

**First:** save this file verbatim to `specs/06b-prompt-caching.md`.

---

## Why this matters (tell George in 3–4 sentences before starting)

The baseline says 88% of the cost is input, and most of that input is the same ~4,900 tokens of instructions and tool definitions sent again on every call. Caching lets the API keep that prefix for a few minutes and charge about 5% of the normal price to read it back, instead of 100%. It's the cheapest big win available, and it makes every eval run in specs 07–12 cheaper. It's also a classic interview question: "your agent costs too much; what's the first thing you do?"

---

## The rules this spec relies on (checked on Anthropic's live docs, 29 October 2026)

Check these again on the current prompt caching and pricing pages before coding, and tell George if anything has changed.

- **Caching is a prefix match.** The request is read in the order `tools` → `system` → `messages`. Any byte that changes early on (a date, a reordered tool, an unsorted JSON dump) breaks the cache for everything after it, silently. No error; the bill is just higher.
- **Minimum cacheable length for `claude-sonnet-5-5`: 512 tokens.** Our ~4,900-token prefix is well above it.
- **Up to 4 breakpoints** (`cache_control` markers) per request. This spec uses 2.
- **Two lifetimes:** 5 minutes (default) and 1 hour. Every cache read resets the 5-minute timer for free.
- **Prices for `claude-sonnet-5-5`, per million tokens:** input $2, 5-minute cache write $2.50 (1.25×), 1-hour write $4 (2×), **cache read $0.10 (0.05×)**, output $10.
- **Automatic caching:** a top-level `cache_control` on the request puts the breakpoint on the last cacheable block and moves it forward as the conversation grows.
- **How to tell it worked:** `usage.cache_creation_input_tokens` (written) and `usage.cache_read_input_tokens` (read). `input_tokens` is only the uncached remainder, so the full prompt size is the sum of all three.

**Expected effect (my estimate, not a measurement):** if the 4,900-token prefix is read from cache on most calls, input cost should fall by well over half, so cost per conversation should land somewhere around £0.02–0.03 against £0.063. Latency may improve a little, because cached tokens don't need reprocessing; don't promise it. Part C measures both.

---

## Pre-flight: verify, don't assume

1. Verify whether the working tree is clean, `uv run pytest -q` passes (report the count), and `notes/numbers.md` has the "Baseline before caching (spec 06)" section. George reported: 9 conversations, median £0.063 per conversation (range £0.030–£0.082), 2.0 s per model call, 3.6 s per turn, 48 model calls, £0.51 in total, prompt version `aae0c61a`. Verify those numbers against the file and the commit it names.
2. **Trace where the request is built.** Find where `system`, `tools` and `messages` are put together for `messages.create` (likely `agent/loop.py` and the prompt module; verify). Tell George in two lines.
3. **Look for anything in the prefix that changes between calls or conversations.** Spec 06 hashes the "filled-in" system prompt, so verify what gets filled in. Check for: today's date or time, the conversation id, the driver's name, email or booking, random ids, `json.dumps` without `sort_keys=True`, tools built from a `set` or a dict whose order could vary, and any `if` that adds a section to the prompt only sometimes.
   - A quick check: verify whether the prompt version hash is the same across all 9 baseline traces. If it differs, something in the prompt changes per conversation.
   - **If you find something that changes per conversation, stop and tell George** before moving it. Moving text out of the system prompt changes what the model sees, so it's his call. Suggest the option you'd pick (for example, putting the changing part in the first user message, after the cached prefix).
4. Verify whether the loop appends the **whole** `response.content` back into `messages` (including any thinking blocks), not just the text. Thinking blocks must be passed back unchanged, or the conversation part of the cache breaks. Verify what `thinking` and `effort` the agent sends, and that they're the same on every call: changing either mid-conversation breaks the cache.
5. Verify the installed `anthropic` SDK version and whether it accepts a top-level `cache_control` argument on `messages.create`. If it doesn't, tell George and use explicit markers only (see Part A, step 3). **Don't upgrade the SDK or add any package without asking.**
6. Verify the prices in `agent/config.py`. Spec 06 asked for cache read and write prices there. The cache read price for `claude-sonnet-5-5` should be **$0.10** per million (0.05× input). If config says $0.20 or $0.30 (the usual 0.1× rule), correct it, update the date-checked comment, and tell George: the baseline's cost was unaffected (no cache reads yet), but the "after" numbers would be wrong.
7. Verify whether the fake client used in tests accepts and ignores extra keyword arguments like `cache_control`. If not, it needs a small change in Part B.

---

## Part A: turn caching on (Must, about 25 min)

1. **Breakpoint 1, the fixed prefix:** send the system prompt as a list of content blocks and put `cache_control: {"type": "ephemeral"}` on the **last system block**. Because tools come before system, this one marker caches tools and system together. Don't add a separate marker on the tools unless you have a reason; explain it if you do.
2. **Breakpoint 2, the conversation:** add a top-level `cache_control={"type": "ephemeral"}` to the request so the growing conversation is cached too. Each call then reads everything up to the previous call and writes only what's new.
3. If pre-flight step 5 found the SDK doesn't support the top-level field, instead put an explicit marker on the last content block of the last message, and make sure it doesn't pile up: only the newest message carries a marker, and there are never more than 4 in total.
4. **Use the 5-minute lifetime.** Calls inside a conversation are seconds apart, and the demo runs follow each other closely, so every call keeps the cache warm. The 1-hour lifetime costs twice as much to write and buys nothing here. Say this to George in one sentence.
5. Make tool definitions deterministic: one fixed order (sorted by name, or the current order if it's already a fixed list; verify) and stable JSON. Changing the tool order would change the prompt version too, so if you change it, say so.
6. **Don't change the wording of the system prompt or the tools.** The prompt version should stay `aae0c61a`, so the before/after compares the same prompt. If the hash changes only because of how the text is wrapped into blocks, make the hash cover the text, not the wrapping, and say so. If anything else changes it, stop and tell George.
7. Keep caching switchable with one setting in `agent/config.py` (for example `PROMPT_CACHING = True`), so you can rerun the "before" if you ever need to. Record it in the trace metadata next to the prompt version.

Tracing should need no changes: spec 06 already records the cache fields and works out cost from them. Verify that the Langfuse generation shows non-zero cache reads on a second call.

---

## Part B: offline tests (Must, about 20 min)

In `tests/test_caching.py` (or next to the existing loop tests, whichever matches the repo), all offline:

1. The request sent to the (fake) client has `cache_control` on the last system block, and the top-level `cache_control` (or the explicit message marker from Part A step 3).
2. With `PROMPT_CACHING = False`, no `cache_control` appears anywhere.
3. **The prefix is identical across conversations:** build the `tools` and `system` for two different conversations (different drivers, bookings, dates) and assert they're byte-for-byte equal once serialised. This is the test that catches a future "add today's date to the prompt" change.
4. Never more than 4 breakpoints in one request, even after many turns.
5. The cost calculation uses $0.10 per million for cache reads and $2.50 for 5-minute writes, for a known token count. Update the spec 06 cost test if the price changed.

Run `uv run pytest -q`.

---

## Part C: rerun the baseline (Must, about 25 min)

1. **Same settings as spec 06:** the same three demos, three times each (9 conversations), throwaway database copies, same model, effort and `MAX_TURNS`, tracing on. Use whatever command spec 06 used (George mentions `--baseline 3`; verify the flag name).
2. Print the estimated cost before starting and the actual cost after. It should be well under the baseline's £0.51. If the estimate is above £0.60, stop and tell George.
3. Extend `scripts/baseline_report.py` (or wherever spec 06 put it; verify) to also print:
   - **cache hit rate by tokens:** cache read ÷ (input + cache write + cache read), across all calls;
   - **share of calls with any cache read**, and which calls had none (expected: only the very first call of the run, plus any call after a gap of more than 5 minutes);
   - **cost per model call**, as well as per conversation. The model may make a different number of calls in a run, so cost per call is the fairer like-for-like number;
   - median and max **time to first token** too, if the per-call records have it (verify). Caching mostly helps that part.
4. Run the report on both runs and show George a before/after table: n, model calls, cost per conversation (median, min, max), cost per call (median), latency per call and per turn (median, max), input / cache write / cache read tokens per conversation (median), hit rate.

**Be honest about the sample.** Nine conversations is too few for a p95, so report the median and the maximum only, as in spec 06. Also say whether the number of model calls per conversation changed between runs: if it did, part of any cost change is the model behaving differently, not caching. Give the per-conversation numbers side by side so George can see that.

---

## Part D: write it down (Must, about 10 min)

1. In `notes/numbers.md`, add "After caching (spec 06b)": date, commit, prompt version, n, the table from Part C, and what the run cost. Put the before and after next to each other.
2. Under it, three or four plain sentences: what changed, how big, what didn't change (for example latency), and anything surprising.
3. Ask George to open one trace from the new run in Langfuse and check: the first call shows a cache write, later calls show cache reads, and the cost on the trace matches the report.

---

## Part E: a standing check (Should, about 10 min)

Caching usually breaks later, quietly, when someone edits how the prompt is built. Make the report warn about it:

- If any call **after the first in a conversation** has zero cache reads, the baseline report prints a clear warning with the conversation id and call number.
- Mention in `CLAUDE.md` (one line, under working style or testing) that a change to how the prompt or tools are built must keep the prefix test in Part B passing.

This is free (it reads our own records) and it's the thing spec 11's CI can lean on later.

---

## Wrap up

- Run `uv run pytest -q` one last time.
- README: one line under what the agent does ("caches the instructions and conversation; cost per conversation went from £X to £Y on 9 demo runs").
- Commit ("Spec 06b: prompt caching with before/after numbers") and push.
- Suggest three `LOG.md` lines.

---

## Acceptance criteria

- [ ] The system prompt and tools are cached with a marker on the last system block; the conversation is cached with top-level (or one explicit, moving) caching; never more than 4 breakpoints.
- [ ] One config switch turns caching off, and an offline test proves no markers are sent when it's off.
- [ ] An offline test proves the tools and system prompt are byte-identical across different conversations.
- [ ] The prompt version is unchanged (`aae0c61a`), or George has agreed to the change.
- [ ] The cache read price in `config.py` is checked against the live pricing page and dated.
- [ ] `notes/numbers.md` has the after numbers next to the baseline: cost per conversation and per call, latency, tokens by type, hit rate, n, and what the run cost.
- [ ] All tests pass; no new dependencies.

## Questions George will ask you; answer briefly and plainly

- Why does one marker on the system prompt also cache the tools?
- What would silently break the cache, and how would we notice?
- Why the 5-minute lifetime and not the 1-hour one?
- Why does the first call of a run cost slightly *more* than before?
- Why is cost per call a fairer comparison than cost per conversation here?
- Why didn't latency drop as much as cost?

## Out of scope today

A shorter API timeout; merging the signpost search sections; any change to the prompt wording, tools, model or effort; the 1-hour lifetime and pre-warming the cache; the Batch API; cache diagnostics (beta); retiring `kb-015`; eval datasets (spec 07).
