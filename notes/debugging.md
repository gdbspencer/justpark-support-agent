# Debugging from traces

> Unofficial prototype, not affiliated with JustPark. All data is synthetic.
> These notes are for George. The agent never reads `notes/`.

Interview practice from spec 06, part E: "walk me through debugging a bad conversation from the trace." Each case is worked out from the Langfuse trace alone, as far as possible: what the driver saw, what the trace shows, the root cause, and what would fix it. The conversation id is the session in Langfuse and the log file in `logs/`.

## 1. A turn that never finished (conversation 20261028-165851, 28 October)

**What the driver saw:** nothing. After asking "How late can I cancel for free?", the chat sat on "Thinking…" until it was stopped 49 minutes later.

**What the trace shows:** the driver turn has two normal model calls, of 2.0 and 1.9 seconds, each followed by a help-centre search. The third model call opened at 16:58:55 and stayed open for 2,943 seconds, with no output and no stop reason. Its token count of 703 is Langfuse's own guess from the small input we record, not a real figure: the request never came back.

**Root cause:** Claude's API never answered that request, and the client kept waiting. Its timeout is ten minutes per read, and even that didn't end it (the laptop also slept for part of the wait). The rerun a few minutes later, with the same message, finished in 6 seconds, so this was a one-off on the API side, not something in the conversation.

**Fix:** a much shorter timeout on the API client, say 60 seconds, so a stuck call becomes an ordinary API error and the driver gets the apology and can try again, which the loop already does for other API errors. That changes the agent's behaviour, so it belongs in a later spec, with a test using a fake client that never replies.

## 2. The outdated article ranked first (conversations 20261028-165851 and 20261028-174820)

**What the driver saw:** the right policy (free up to 24 hours before the start, 50% after that) plus an extra line: "The help centre also has an older article that says free cancellation runs until 1 hour before the start."

**What the trace shows:** in both conversations, the first search, "cancel booking refund", returned kb-015 (last updated 2025-09-12) in places 1 to 3, with the current article, kb-006 (2026-08-20), fourth. The model then searched again using the 24-hour wording, answered from kb-006 and cited it. That second search is the tell: it already "knew" the answer from somewhere other than the first search.

**Root cause:** keyword search rewards kb-015's exact words ("cancel", "money back") over kb-006's "cancelling", and the stale article is still in the index. The model resisted it by comparing the dates, but it can only do that when the current article comes back too.

**Fix:** retire kb-015 from the help centre, so it can't be retrieved at all (kept for now on purpose: it's the trap). Until then, the "follow the most recently updated source" rule in the prompt is the backstop, and the confirmation step protects the driver either way, because it quotes the cancellation tool's exact refund.

## 3. The wrong article ranked first, every time (demo 2: 20261029-133319, -133354 and -133428)

**What the driver saw:** a good conversation: an apology, the £65 refund request explained as needing a person's approval, and "(Source: What to do if your space is occupied)". Nothing looked wrong.

**What the trace shows:** in its first model call the agent asked for two tools at once, the booking lookup and a help-centre search for "space occupied". The search span ranked "What to do if the EV charger isn't working" (kb-026) first, with a score of 5.35, "Refunds when you couldn't park" (kb-007) second, and the article that actually answers the question, "What to do if your space is occupied" (kb-001), only third, at 4.09. The snippet for the top result is a one-sentence section, "If you couldn't park at all": "If the space itself was blocked or occupied, see our article on what to do if your space is occupied." All three runs gave the same order.

**Root cause:** the top "match" is a signpost to the right article, not an answer. Keyword search counts shared words and favours short chunks, so about 20 words containing "space" and "occupied" twice each beat kb-001's 196-word opening section. The agent read all four results and cited the right one, which hid the problem: only the trace shows it.

**Fix:** stop tiny signpost sections from being chunks of their own, for example by merging any section under about 50 words into the one before it, or by leaving "see our article on…" lines out of the index. Then measure the change against the BM25 baseline on the golden set (spec 07), so it's judged on many questions, not just this one.

## Not traced: the "she" in demo 3's ticket

The spec suggests the "she" guess in demo 3's escalation summary, but that happened in spec 05, before tracing existed, so there's no trace to read. The prompt fix ("never guess their name or gender") is in place, and all three traced baseline runs of demo 3 wrote a `safety`/`urgent` ticket with no guessed pronoun. It's a candidate for the golden set rather than this drill.
