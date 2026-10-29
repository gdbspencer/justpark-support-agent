"""Tracing: a masked record of every driver turn, sent to Langfuse when it's switched on.

This is the only file that imports langfuse. Tracing is on only when both Langfuse keys are
set and TRACING isn't "off"; otherwise every function here does nothing and nothing leaves
the laptop. A tracing failure never breaks a conversation: the first one is logged as a
single warning, and tracing switches itself off for the rest of the run.

One trace per driver turn, and one session per conversation:

    driver turn                the driver's message in, the agent's reply out
    ├── model call             tokens, latency and cost of one request to Claude
    ├── lookup_booking         a tool: masked arguments in, masked result out
    ├── search_kb              another tool...
    │   └── help-centre search     ...and the ranked articles behind its answer
    └── model call
"""

import hashlib
import logging
import os
import subprocess
import time
from contextlib import contextmanager
from functools import cache

from agent import config
from agent.conversation_log import mask

log = logging.getLogger(__name__)

# Anthropic's name for each kind of token -> ours, which is also its key in config's prices.
TOKEN_FIELDS = {"input_tokens": "input", "output_tokens": "output",
                "cache_read_input_tokens": "cache_read", "cache_creation_input_tokens": "cache_write"}

_client = None      # the Langfuse client, once created
_looked = False     # whether we've checked the environment for keys yet
_warned = False     # a tracing error is reported once, not on every turn


# --- On or off ----------------------------------------------------------------------

def wanted():
    """Tracing is on only when both keys are set and TRACING isn't "off"."""
    keys_set = os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")
    return bool(keys_set) and os.environ.get("TRACING", "").strip().lower() != "off"


def enabled():
    """Whether traces are being sent. The client is created on first use, which is after
    the chat or the demo runner has loaded .env."""
    global _client, _looked
    if not _looked:
        _looked = True
        if wanted():
            _client = _guard(create_client)
    return _client is not None


def create_client(**options):
    """The Langfuse client. The keys and the EU address come from LANGFUSE_* in .env."""
    from langfuse import Langfuse, is_langfuse_span    # only here, so untraced runs never load it
    client = Langfuse(
        mask=masked,                          # runs on every input, output and metadata value we send
        should_export_span=is_langfuse_span,  # send only the spans this file makes, nobody else's
        **options)
    logging.getLogger("opentelemetry.exporter.otlp.proto.http.trace_exporter").addFilter(OneWarningForExportProblems())
    # Wrong keys or no network: fail once, now, clearly. (Tests export to memory instead.)
    if not options.get("span_exporter") and not client.auth_check():
        raise RuntimeError("Langfuse didn't accept the keys")
    return client


def masked(*, data, **kwargs):
    """The mask hook: the same masking as the logs (emails, phone numbers, number plates)."""
    return mask(data)


def flush():
    """Send anything still queued. The chat and the demo runner call this on exit."""
    if _client is not None:
        _guard(_client.flush)


def _guard(action):
    """Run one Langfuse call. If it fails, warn once and switch tracing off; never raise."""
    try:
        return action()
    except Exception as error:
        _switch_off(error)
        return None


def _switch_off(error):
    global _client
    _client = None
    _warn_once("Tracing switched off after an error: %s: %s", type(error).__name__, error)


def _warn_once(message, *args):
    global _warned
    if not _warned:
        _warned = True
        log.warning(message, *args)


class OneWarningForExportProblems(logging.Filter):
    """If Langfuse goes down mid-run, the exporter retries in the background and logs every
    failed attempt. This turns all of that into one warning of ours; the agent carries on."""

    def filter(self, record):
        _warn_once("Couldn't send traces to Langfuse; the agent carries on. %s", record.getMessage()[:120])
        return False


# --- The three kinds of record, plus the turn around them ------------------------------

@contextmanager
def turn(conversation_id, source, driver_message, prompt, labels=None):
    """The trace for one driver turn. Model calls and tool calls made inside the block are
    nested in it, and the session groups the turns of one conversation."""
    with _inside(lambda: _propagate(**trace_attributes(conversation_id, source, prompt, labels))):
        with _observation("driver turn", "agent", input=driver_message) as root:
            yield Turn(root)


@contextmanager
def model_call(new_messages):
    """A generation for one request to Claude. Its input is only what's new since the last
    call (the driver's message or the tool results), not the whole history again."""
    with _observation("model call", "generation", input=new_messages, model=config.MODEL,
                      model_parameters={"max_tokens": config.MAX_TOKENS, "effort": config.EFFORT}) as generation:
        yield ModelCall(generation)


@contextmanager
def tool_call(name, arguments):
    """A span for one tool the model asked for: its arguments in, its result out."""
    with _observation(name, "tool", input=arguments) as span:
        yield ToolCall(span, name)


@contextmanager
def search(query, audience):
    """A retriever span: the help-centre query, and the ranked articles it found."""
    with _observation("help-centre search", "retriever", input={"query": query, "audience": audience}) as span:
        yield Search(span)


def event(name, **details):
    """A moment worth flagging on the trace: an API retry, the turn cap, a hand-off to a person."""
    if enabled():
        _guard(lambda: _client.create_event(name=name, metadata=details, level="WARNING"))


class Turn:
    def __init__(self, observation):
        self.observation = observation

    def finish(self, reply, ending):
        """The reply, and how the turn ended. Anything but "answered" is flagged, so it stands out."""
        level = "DEFAULT" if ending == "answered" else "ERROR" if ending == "api_error" else "WARNING"
        _update(self.observation, lambda: {"output": reply, "level": level, "metadata": {"ending": ending}})


class ModelCall:
    def __init__(self, observation):
        self.observation = observation

    def record(self, response, call):
        """What the model said or asked for, and the call's tokens, latency and cost."""
        def fields():
            cost = cost_of(call["tokens"])
            return {"output": [describe(block) for block in response.content],
                    "usage_details": call["tokens"],
                    "cost_details": {**cost["by_type_usd"], "total": cost["usd"]},
                    "metadata": {key: call[key] for key in ("stop_reason", "latency_ms", "cost_usd", "cost_gbp")}}
        _update(self.observation, fields)


class ToolCall:
    def __init__(self, observation, name):
        self.observation, self.name = observation, name

    def record(self, result, is_error):
        def fields():
            metadata = {"is_error": is_error}
            if summary := outcome(self.name, result):
                metadata["outcome"] = summary
            return {"output": result, "metadata": metadata, "level": "WARNING" if is_error else "DEFAULT"}
        _update(self.observation, fields)


class Search:
    def __init__(self, observation):
        self.observation = observation

    def record(self, ranked):
        _update(self.observation, lambda: {"output": ranked})


def _observation(name, as_type, **fields):
    return _inside(lambda: _client.start_as_current_observation(name=name, as_type=as_type, **fields))


def _propagate(**attributes):
    from langfuse import propagate_attributes
    return propagate_attributes(**attributes)


def _update(observation, make_fields):
    """Add fields to an observation. They're only worked out when tracing is on, and any
    error doing so (ours or Langfuse's) switches tracing off rather than reaching the agent."""
    if observation is not None:
        _guard(lambda: observation.update(**make_fields()))


@contextmanager
def _inside(make_context):
    """Run the block inside `make_context()` when tracing is on. If Langfuse can't open or
    close it, tracing switches off and the block runs anyway. Errors raised by the block
    itself always come out unchanged."""
    context = value = None
    if enabled():
        try:
            context = make_context()
            value = context.__enter__()
        except Exception as error:
            _switch_off(error)
            context = None
    try:
        yield value
    except BaseException as error:
        _close(context, error)          # the span records the error, then it carries on upwards
        raise
    _close(context, None)


def _close(context, error):
    if context is None:
        return
    try:
        if error is None:
            context.__exit__(None, None, None)
        else:
            context.__exit__(type(error), error, error.__traceback__)
    except Exception as close_error:
        if close_error is not error:    # passing the block's own error back up is normal
            _switch_off(close_error)


# --- Numbers and words for the trace -----------------------------------------------------

def measure(response, started):
    """One model call in numbers: tokens, latency and cost, all worked out by our code."""
    usage = getattr(response, "usage", None)
    tokens = {ours: getattr(usage, theirs, None) or 0 for theirs, ours in TOKEN_FIELDS.items()}
    cost = cost_of(tokens)
    return {"model": config.MODEL, "stop_reason": response.stop_reason,
            "latency_ms": round((time.monotonic() - started) * 1000), "tokens": tokens,
            "cost_usd": round(cost["usd"], 6), "cost_gbp": round(cost["gbp"], 6)}


def cost_of(tokens):
    """US dollars by kind of token, and the totals in dollars and pounds, from config's prices."""
    prices = config.PRICES_USD_PER_MILLION_TOKENS
    by_type = {kind: count * prices[kind] / 1_000_000 for kind, count in tokens.items()}
    usd = sum(by_type.values())
    return {"by_type_usd": by_type, "usd": usd, "gbp": usd * config.USD_TO_GBP}


def describe(block):
    """A content block in plain form, without the long signatures thinking blocks carry."""
    if block.type == "text":
        return {"text": block.text}
    if block.type == "tool_use":
        return {"tool": block.name, "input": block.input}
    if block.type == "thinking":
        return {"thinking": block.thinking}
    return {"type": block.type}


def outcome(name, result):
    """What a write tool did, in plain words: "refund: pending_approval £39.00". None for reads."""
    if name not in ("cancel_booking", "issue_refund", "update_vehicle", "escalate_to_human"):
        return None
    if "error" in result:
        return f"refused: {result['error']}"
    if result.get("needs_confirmation"):
        return "nothing changed yet: waiting for the driver's yes"
    if name == "issue_refund":
        return f"refund: {result['status']} £{result['amount_gbp']:.2f}"
    if name == "cancel_booking":
        ends = f", ends {result['ends_on']}" if result.get("ends_on") else ""
        return f"cancelled: refund £{result['refund_gbp']:.2f}{ends}"
    if name == "update_vehicle":
        return f"plate changed to {result['new_registration']}" if result.get("changed") else "plate unchanged"
    return f"ticket {result['ticket']} ({result['category']}, {result['urgency']})"


def trace_attributes(conversation_id, source, prompt, labels=None):
    """What every observation in the turn shares: its session, where it ran, and which
    model, settings, code and prompt produced it, plus any labels (an eval's case id, say)."""
    version = prompt_version(prompt)
    return {"session_id": conversation_id, "tags": [source], "trace_name": "driver turn", "version": version,
            "metadata": {"model": config.MODEL, "effort": config.EFFORT, "max_turns": config.MAX_TURNS,
                         "commit": git_commit(), "prompt_version": version, "prompt_words": len(prompt.split()),
                         "prompt_caching": config.PROMPT_CACHING, **(labels or {})}}


def prompt_version(prompt):
    """The first 8 characters of the filled-in prompt's hash: a change of a single word shows."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:8]


@cache
def git_commit():
    """The short commit hash, with "-dirty" if tracked files have uncommitted changes, or
    "unknown". Untracked files (an editor's settings folder, say) don't change what runs."""
    try:
        commit = _git("rev-parse", "--short", "HEAD")
        return commit + ("-dirty" if _git("status", "--porcelain", "--untracked-files=no") else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _git(*args):
    return subprocess.run(["git", *args], cwd=config.ROOT, capture_output=True, text=True,
                          check=True, timeout=5).stdout.strip()
