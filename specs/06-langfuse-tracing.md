# Spec 06: Langfuse tracing and the cost and latency baseline

**Version:** 28 October 2026.
**Time box:** about 2 hours. Parts A–D are **Must**; Part E is **Should**.
**Outcome:** every conversation shows up in Langfuse (Cloud, EU region) as a readable trace of each model call, tool call and help-centre search, with personal details masked. Tracing is off unless keys are set, so tests and the chat still work without it. You end with a measured baseline for cost and latency per conversation, which spec 06b (prompt caching) will compare against.

Read `CLAUDE.md` first and follow its working style throughout. All data is synthetic; this is an unofficial prototype.

**First:** save this file verbatim to `specs/06-langfuse-tracing.md`.

---

## Why this matters (tell George in 3–4 sentences before starting)

The JSONL logs show *what* happened. A trace shows *how*: which model call took how long, what it cost, which tool ran with what arguments, and what the search actually returned and in what order. That's how you debug "the agent made up a policy" in minutes instead of guessing. It's also the first thing an enterprise buyer asks: "can we see what it did, and where does the data go?"

---

## Pre-flight: verify, don't assume

1. Verify whether the working tree is clean at `cbe2a7c` or later, and `uv run pytest -q` gives 158 passed plus 2 expected failures (as reported).
2. Verify whether the spec 05 `LOG.md` lines were added, and whether the `v0` tag exists. If not, mention it. **Neither blocks this spec.**
3. Find where the code calls the model, runs tools and runs `search_kb`. Verify whether `agent/loop.py` still sends events through `on_event(kind, **details)` (reported: `tool_call`, `tool_result`, `assistant`, `error`, `max_turns_hit`) and whether those events carry timings and token usage. Tell George in two lines what you found, because it decides where the tracing hooks go.
4. Verify which function in `agent/conversation_log.py` does the masking, and whether it can be imported on its own.
5. Verify whether `lookup_booking` (or any other tool) returns the driver's **name**. The logs don't mask names today.
6. **Before writing any Langfuse code, read the current Langfuse Python SDK docs** (getting started, tracing, masking, sessions, flushing). Don't rely on memory: the SDK changes between major versions. Tell George which SDK version you're installing and which API style it uses (decorators, context managers or both).

---

## George's setup (about 10 minutes; he does this, not you)

Walk George through it and wait until he says it's done:

1. Create a free Langfuse Cloud account in the **EU region**, and a project called `justpark-support-agent`.
2. Create an API key pair in the project settings.
3. Add three lines to `.env`. Never print them, and only report "set / not set" for each:
   ```
   LANGFUSE_PUBLIC_KEY=
   LANGFUSE_SECRET_KEY=
   LANGFUSE_HOST=          # the EU Cloud address from the Langfuse docs
   ```
   (Use whatever variable names the current SDK expects; verify them in the docs.)
4. Add the same three names, with empty values, to `.env.example`. Check afterwards that `.env.example` is still empty of secrets.

**Dependency:** add `langfuse` with `uv add langfuse`. George approved this on 28 October. Don't add any other new package (for example an OpenTelemetry auto-instrumentation library) without asking.

---

## Part A: a small tracing module that switches itself off (Must, about 25 min)

1. Create `agent/tracing.py`. It's the **only** file that imports `langfuse`.
2. Tracing is **on** only when the keys are set **and** `TRACING` isn't `off` in the environment. Otherwise every function is a no-op and nothing touches the network.
3. Tests must never send traces. Make sure `tests/conftest.py` turns tracing off for every test (for example, set `TRACING=off`), whatever is in `.env`.
4. Add a `flush()` that the chat and the demo runner call on exit, so short runs don't lose their last trace.
5. If Langfuse is unreachable or errors, the agent carries on normally. Tracing must never break a conversation. Log one warning, not a stack trace on every turn.

Keep the loop readable. Prefer a few clear `with tracing.span(...)` lines (or the SDK's equivalent) at the three call sites over spreading Langfuse calls through the code. Explain your choice to George in two sentences.

---

## Part B: what each trace contains (Must, about 35 min)

Use Langfuse's model: **one trace per driver turn** (from the driver's message to the agent's final reply), grouped into a **session** per conversation. Use the same conversation id as the JSONL log file name, so a trace and its log can be matched.

**On each trace (the driver turn):**
- Input: the driver's message (masked). Output: the agent's final reply (masked).
- How the turn ended: `answered`, `fallback_max_turns`, `fallback_max_tokens`, `refusal`, `api_error`, or `auto_escalated`. Use whatever the loop actually distinguishes; verify.
- Metadata: model, effort, `MAX_TURNS`, the git commit (short hash, `unknown` if not available), and a **prompt version**: the first 8 characters of a hash of the filled-in system prompt, plus its word count.
- Tags: `chat`, `demo` or `eval`, depending on where it was run from.

**One generation per model call**, nested in the turn:
- Model name, `stop_reason`, latency in milliseconds.
- Token usage: input, output, and the **cache read** and **cache write** fields if the API returns them (they'll be zero until spec 06b, but record them now so 06b needs no tracing changes).
- **Cost in GBP and USD, worked out by our code** from prices in `agent/config.py`. Don't rely on Langfuse knowing the price of `claude-sonnet-5-5`. Check the prices on Anthropic's current pricing page and write the date checked in a comment next to them. Include the cache read and write prices too. Use one fixed USD→GBP rate in config, with a comment saying it's approximate.
- The input to the generation can be large (the whole history each time). Record the **new** messages since the last call rather than the whole history each time, if the SDK makes that simple. If not, record the whole history, masked, and say so.

**One span per tool call**, nested in the generation's turn:
- Tool name, arguments (masked), result (masked), `is_error`, duration.
- For write tools, also the outcome in plain words where it exists (for example `refund: pending_approval £39.00`). It's what makes a trace readable at a glance.

**For `search_kb`, a retrieval span** with the query, the audience filter, and the ranked results as a list of `{rank, doc_id, title, last_updated, score}`. The chunk text can be cut to the first 200 characters.

**Events** on the turn for `max_turns_hit`, the automatic hand-off to a human, and API retries.

---

## Part C: masking on the trace path (Must, about 20 min)

1. **Everything that goes to Langfuse goes through the same masking as the logs.** Reuse the function in `agent/conversation_log.py`; don't write a second copy. If the SDK has a mask hook on the client, use it so nothing can slip past; if not, mask in `agent/tracing.py` before sending. Tell George which.
2. If pre-flight step 5 found driver names in tool results, mask those on the **trace path** (for example by the field name) and say so. Leave the JSONL logs as they are unless George asks.
3. Tests (offline, no network), in `tests/test_tracing.py`:
   - With no keys, or with `TRACING=off`, the tracing functions do nothing and a full fake-client conversation still works.
   - The payload that **would** be sent for a tool span has the email, phone and plate masked, and the booking reference and amounts untouched. Test this through the mask function the tracing module actually uses, or a fake Langfuse client, not by calling the real service.
   - The cost calculation gives the right figure for a known token count, including cache read and write tokens.
   - A tracing error (a fake client that raises) doesn't break the turn.
4. Run `uv run pytest -q`.

---

## Part D: the baseline (Must, about 25 min)

1. With tracing on, run each of the three demos **three times** on throwaway database copies (as `demos/run_demo.py` already does): 9 conversations. Print the total cost before starting (estimated) and after (actual). It should be well under £1; if the estimate is higher, stop and tell George.
2. Write a small script, `scripts/baseline_report.py` (or a function in the demo runner, whichever is simpler; verify there's no existing script folder convention first). It reads the numbers from our own per-call records, not from the Langfuse API, and prints:
   - n conversations, n model calls, n driver turns;
   - cost per conversation: median, min, max (GBP);
   - latency per model call and per driver turn: median and max;
   - input, output and cache tokens per conversation: median.
3. **Be honest about the sample size.** Nine conversations is too few for a meaningful p95, so report the median and the maximum, and say so. The golden set in spec 07 will give enough runs for p95.
4. Add a `notes/numbers.md` file (create it if it doesn't exist) with a section "Baseline before caching (spec 06)": the date, the commit, n, the numbers above, and what the run cost. This is the "before" for spec 06b.
5. Ask George to open one trace in Langfuse and check that he can follow it without the code: driver message → model call → tool call → search results → reply.

---

## Part E: a debugging drill (Should, about 15 min)

Pick three conversations from the traces that did something odd or interesting (for example the "she" guess in demo 3's ticket before the fix, a search that ranked `kb-015` first, or a turn with more model calls than expected). For each, write one paragraph in `notes/debugging.md`: what the driver saw, what the trace shows, the root cause, and what would fix it. Use the trace alone, not the code, as far as possible. This is interview practice: "walk me through debugging a bad conversation from the trace".

---

## Wrap up

- Run `uv run pytest -q` one last time.
- Update the README: one line in "How to run it" on turning tracing on and off, and move "Tracing with Langfuse" from "What's next" to what the agent does. Add a line under the data story: traces go to Langfuse Cloud (EU), masked first.
- Commit ("Spec 06: Langfuse tracing and cost/latency baseline") and push.
- Suggest three `LOG.md` lines.

---

## Acceptance criteria

- [ ] With keys set, a chat turn shows in Langfuse as one trace with nested model calls, tool calls and search results, grouped by conversation.
- [ ] With no keys, or `TRACING=off`, the chat, the demos and all tests work and nothing is sent.
- [ ] Emails, phones, plates (and names, if tool results contain them) are masked in everything sent to Langfuse, proved by an offline test.
- [ ] Each model call records tokens (including cache fields), latency and cost worked out by our code from dated prices in `config.py`.
- [ ] Each trace records the prompt version and commit.
- [ ] `notes/numbers.md` has the baseline with n, median and max, and what the run cost.
- [ ] All tests pass; `langfuse` is the only new dependency.

## Questions George will ask you; answer briefly and plainly

- What's the difference between a trace, a span, a generation and a session?
- Why do we work out the cost ourselves instead of trusting the tracing tool?
- Why record a prompt version on every trace?
- What exactly leaves my laptop when tracing is on, and where does it go?
- Why is nine conversations not enough for a p95?

## Out of scope today

Prompt caching (spec 06b), eval datasets and scores in Langfuse, LLM-as-judge, Langfuse prompt management, OpenTelemetry auto-instrumentation packages, dashboards, retiring `kb-015`, and any change to the agent's behaviour or prompt.
