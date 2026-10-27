# Spec 00b: fix the stale model line in `CLAUDE.md`

**Version:** 26 October 2026.
**Time box:** about 5 minutes. Do it at the start of the next session, before spec 04.
**Outcome:** `CLAUDE.md` points at `agent/config.py` as the single source of truth for the model ID, instead of naming an old model.

**First:** save this file verbatim to `specs/00b-claude-md-model-line.md`.

---

## Pre-flight: verify, don't assume

1. Verify whether the repo's `CLAUDE.md` Stack table still says: "Model ID lives in `agent/config.py` (start with `claude-sonnet-5`, and verify whether that is the current Sonnet model ID in Anthropic's docs)".
2. Verify whether `agent/config.py` sets `MODEL = "claude-sonnet-5-5"` (reported). Report the actual value to George.
3. Verify whether the repo's `CLAUDE.md` has the mutation-check line under "How to work with George" ("**Mutation checks:** before a check that edits code temporarily, delete `__pycache__` folders…"). It was reported as added in 03b. If it's missing, tell George; don't add it without asking.

**Don't overwrite `CLAUDE.md`** with `specs/00-CLAUDE.md` or any other copy: the repo version is newer. Edit only the line below.

---

## The change (Must)

In the Stack table, replace the Model row's text with:

> Anthropic Python SDK with tool use. The model ID and its settings live in `agent/config.py`, which is the single source of truth. Don't name a model ID anywhere else. Before changing it, check Anthropic's current docs.

Explain to George in two sentences why naming the model in one place only is better than repeating it in `CLAUDE.md`.

## Also check, but don't change without asking

- The Stack table's "Python 3.11+" line. The repo is reported to pin 3.12 (`.python-version` and `requires-python = ">=3.12"`). Verify, tell George, and offer to change it to "Python 3.12, managed with `uv`".

---

## Wrap up

- Run `uv run pytest -q` (nothing should change).
- Commit ("CLAUDE.md: point to config.py for the model ID") and push.
- No `LOG.md` entry needed; mention it in the spec 04 entry.

## Acceptance criteria

- [ ] `CLAUDE.md` no longer names `claude-sonnet-5`, and points to `agent/config.py`.
- [ ] Nothing else in `CLAUDE.md` changed (unless George agreed to the Python line).
- [ ] George knows whether the mutation-check line is there.
