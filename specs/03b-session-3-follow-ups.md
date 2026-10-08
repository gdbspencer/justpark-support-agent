# Spec 03b: follow-ups from session 3

**Time box:** about 10 minutes. No new features.
**Outcome:** the API key is confirmed safe, the agent stops guessing names, the stale-file lesson is recorded where future sessions will see it, and `LOG.md` is up to date.

Read `CLAUDE.md` first and follow its working style throughout.

---

## Pre-flight: verify, don't assume

1. Verify whether the repo is at commit `0f9eb8d` or later with a clean working tree.
2. Verify whether `uv run pytest` passes (George reported 100 passed).

---

## Part A: check that the API key never reached git (Must)

`.env.example` went missing during session 3 and was restored. Make sure no key slipped into the repo along the way. **Never print a key, or any line that contains one.** Report only whether something was found and in which commit.

1. Verify whether `.env.example` in `HEAD` has an empty value: `ANTHROPIC_API_KEY=` with nothing after it.
2. Verify whether `.env` is ignored by git (`git check-ignore .env`).
3. Verify whether any commit in the full history contains an Anthropic key. For example, search for the string `sk-ant` with `git log --all -S "sk-ant" --oneline`.
4. If anything is found, stop. Tell George to rotate the key in the Claude Console straight away. Don't rewrite git history without his say-so.

---

## Part B: stop the agent guessing names (Must)

In session 3, the agent replied "Thanks, Bradley". It had guessed the name from the email address, even though `lookup_booking` doesn't return a name. That goes beyond what the tool said. Names also aren't masked in the logs.

1. Add one line to `agent/prompts/system.md`: "Don't address the driver by name unless they've told you their name. Never guess it from an email address."
2. Ask George to re-run the "How do I get in?" check, using `JPB-6104478` and its email, to confirm the agent no longer uses the name.
3. Explain to George in two sentences why this is a soft rule (prompt) rather than a hard one (code), and why it makes a good first eval case later.

---

## Part C: make the stale-file lesson stick (Must)

Claude Code doesn't remember anything between sessions. `CLAUDE.md` is how a lesson carries over.

Add this line under "How to work with George" in `CLAUDE.md`:

> **Mutation checks:** before a check that edits code temporarily, delete `__pycache__` folders and run with `PYTHONDONTWRITEBYTECODE=1`, so stale compiled files can't hide the change.

Explain to George in one sentence what a stale compiled (`.pyc`) file is.

---

## Part D: log and wrap up (Must)

1. Append this entry to `LOG.md`:

   ```
   ## 2026-10-08 (session 3)
   - Worked: agent loop, lookup_booking, system prompt, terminal chat and masked logs (0f9eb8d). Model is claude-sonnet-5-5; 100 tests pass.
   - Broke: .env.example went missing (restored, key confirmed never committed). A mutation check ran against stale compiled files; a test caught it, and CLAUDE.md now says how to avoid it. The agent guessed a driver's name from their email; fixed in the prompt, and it's the first eval case.
   - Next: spec 04 (write tools, the £40 rule, escalation).
   ```

2. Run `uv run pytest`.
3. Commit ("Session 3 follow-ups: name rule, CLAUDE.md note, log") and push.

---

## Acceptance criteria

- [ ] No Anthropic key appears anywhere in the git history, and `.env` is ignored.
- [ ] The agent no longer addresses drivers by a guessed name.
- [ ] `CLAUDE.md` contains the mutation-check line.
- [ ] `LOG.md` has the session 3 entry.
- [ ] All tests pass, and the work is committed and pushed.

## Out of scope

Spec 04's tools, prompt caching, evals.
