"""Tracing, tested offline: nothing here talks to Langfuse.

Most tests use the real Langfuse SDK with an in-memory exporter, so they check exactly what
would have been sent, after Langfuse has run our mask hook. Its address is a closed local
port, so even a stray network call would go nowhere. (Attribute names like
"langfuse.observation.input" are how the SDK stores each field on the way out.)
"""

import json
import time
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agent import db, loop, tracing

ANPR = "JPB-6104478"            # test booking 3: £12.00, at a car park with number plate cameras
PHONE = "07700 900123"
USAGE = SimpleNamespace(input_tokens=6000, output_tokens=200, cache_read_input_tokens=0,
                        cache_creation_input_tokens=0)


def scripted(*replies):
    """A stand-in for the Anthropic client that gives these replies in order."""
    queue = list(replies)
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **request: queue.pop(0)))


def asks_for(name, **tool_input):
    return SimpleNamespace(stop_reason="tool_use", usage=USAGE, content=[
        SimpleNamespace(type="tool_use", id=f"toolu_{name}", name=name, input=tool_input)])


def says(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, usage=USAGE, content=[SimpleNamespace(type="text", text=text)])


def turn(client, text):
    return loop.run_turn([{"role": "user", "content": text}], client=client,
                         conversation_id="20261028-120000", source="demo")


def only(spans, name):
    (span,) = [span for span in spans if span.name == name]
    return span


def child_of(span, parent):
    return span.parent is not None and span.parent.span_id == parent.context.span_id


def field(span, name):
    """One field as sent. Langfuse sends lists, dicts and metadata values as JSON text, and
    plain text as it is."""
    value = span.attributes[f"langfuse.observation.{name}"]
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


@pytest.fixture(scope="session")
def langfuse_in_memory():
    exporter = InMemorySpanExporter()
    client = tracing.create_client(public_key="pk-lf-offline-test", secret_key="sk-lf-offline-test",
                                   base_url="http://127.0.0.1:9", span_exporter=exporter,
                                   tracer_provider=TracerProvider())
    return client, exporter


@pytest.fixture
def sent(langfuse_in_memory, monkeypatch):
    """Turn tracing on with the in-memory client. sent() returns the spans it would have sent."""
    client, exporter = langfuse_in_memory
    exporter.clear()
    monkeypatch.setattr(tracing, "_client", client)
    monkeypatch.setattr(tracing, "_looked", True)

    def spans():
        client.flush()
        return exporter.get_finished_spans()
    return spans


# --------------------------------------------------------------------------
# Off unless switched on
# --------------------------------------------------------------------------

@pytest.mark.parametrize("keys_set, setting", [(True, "off"), (False, None)])
def test_with_no_keys_or_tracing_off_nothing_is_created_and_the_turn_works(
        keys_set, setting, monkeypatch, fresh_db, email_for):
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        if keys_set:
            monkeypatch.setenv(name, "set-but-tracing-is-off")
        else:
            monkeypatch.delenv(name, raising=False)
    if setting is None:
        monkeypatch.delenv("TRACING", raising=False)

    # Record any attempt to create a client. (Raising wouldn't do: tracing would catch it.)
    attempts = []
    monkeypatch.setattr(tracing, "create_client", lambda **options: attempts.append(options))

    reply = turn(scripted(asks_for("lookup_booking", booking_ref=ANPR, email=email_for(ANPR)),
                          says("Found it.")), "Where's my space?")
    assert reply == "Found it." and not tracing.enabled() and attempts == []


# --------------------------------------------------------------------------
# Masking: what would leave the laptop
# --------------------------------------------------------------------------

def test_a_tool_span_is_sent_masked_with_references_and_amounts_intact(fresh_db, email_for, sent):
    email = email_for(ANPR)
    plate = db.fetch_one("SELECT v.registration FROM bookings b JOIN vehicles v USING (vehicle_id) "
                         "WHERE b.booking_ref = ?", (ANPR,))["registration"]
    summary = f"Driver on {PHONE}, plate {plate}, email {email}: the barrier won't lift."
    turn(scripted(asks_for("lookup_booking", booking_ref=ANPR, email=email),
                  asks_for("escalate_to_human", category="access_problem", urgency="high",
                           summary=summary, booking_ref=ANPR, email=email),
                  says(f"I've passed this on. Your plate {plate} is on the booking.")),
         f"The barrier won't open. {ANPR}, {email}, {PHONE}, {plate}")

    spans = sent()
    everything = json.dumps([dict(span.attributes) for span in spans])
    for raw in (email, PHONE, plate):
        assert raw not in everything                               # in no span, input or output

    ticket = field(only(spans, "escalate_to_human"), "input")
    assert "077** ******" in ticket["summary"] and f"{plate[:4]} ***" in ticket["summary"]
    assert ticket["email"].endswith("***@example.com") and ticket["booking_ref"] == ANPR

    booking = field(only(spans, "lookup_booking"), "output")
    assert booking["booking_ref"] == ANPR and booking["total_gbp"] == 12.0      # untouched
    assert booking["vehicle_registration"] == f"{plate[:4]} ***"


# --------------------------------------------------------------------------
# What a trace contains
# --------------------------------------------------------------------------

def test_a_turn_is_one_trace_with_calls_tools_and_search_results_nested(sent):
    turn(scripted(asks_for("search_kb", query="barrier won't open"), says("Stop at the camera.")),
         "The barrier won't open")
    spans = sent()

    root = only(spans, "driver turn")
    assert root.parent is None and root.attributes["session.id"] == "20261028-120000"
    assert root.attributes["langfuse.trace.tags"] == ("demo",)
    trace = {key.removeprefix("langfuse.trace.metadata."): json.loads(value)
             for key, value in root.attributes.items() if key.startswith("langfuse.trace.metadata.")}
    assert trace["prompt_version"] == tracing.prompt_version(loop.system_prompt())
    assert trace["model"] and trace["effort"] and trace["max_turns"] and trace["commit"]
    assert field(root, "metadata.ending") == "answered" and field(root, "output") == "Stop at the camera."

    first, second = [span for span in spans if span.name == "model call"]
    assert child_of(first, root) and child_of(second, root)
    assert field(first, "usage_details") == {"input": 6000, "output": 200, "cache_read": 0, "cache_write": 0}
    assert field(first, "cost_details")["total"] == pytest.approx(0.014)       # 6,000 x $2/M + 200 x $10/M
    assert field(second, "input")[0]["content"][0]["type"] == "tool_result"    # only what's new, not the history

    tool, search = only(spans, "search_kb"), only(spans, "help-centre search")
    assert child_of(tool, root) and child_of(search, tool)
    best = field(search, "output")[0]
    assert (best["rank"], best["doc_id"]) == (1, "kb-002") and best["score"] > 0


def test_a_turn_that_gives_up_is_flagged_and_shows_the_hand_off(fresh_db, sent):
    turn(scripted(says("Half a sen", stop_reason="max_tokens")), "Help")
    spans = sent()
    root = only(spans, "driver turn")
    assert field(root, "metadata.ending") == "max_tokens" and field(root, "level") == "WARNING"
    hand_off = only(spans, "automatic_hand_off")
    assert child_of(hand_off, root) and field(hand_off, "metadata.ticket").startswith("ESC-")


@pytest.mark.parametrize("name, result, words", [
    ("issue_refund", {"status": "pending_approval", "amount_gbp": 39.0}, "refund: pending_approval £39.00"),
    ("cancel_booking", {"cancelled": True, "refund_gbp": 10.0}, "cancelled: refund £10.00"),
    ("update_vehicle", {"changed": True, "new_registration": "AB12 CDE"}, "plate changed to AB12 CDE"),
    ("escalate_to_human", {"ticket": "ESC-3", "category": "safety", "urgency": "urgent"},
     "ticket ESC-3 (safety, urgent)"),
    ("issue_refund", {"needs_confirmation": True}, "nothing changed yet: waiting for the driver's yes"),
    ("cancel_booking", {"error": "This booking has already finished."}, "refused: This booking has already finished."),
    ("lookup_booking", {"status": "active"}, None),
])
def test_write_tools_get_a_plain_words_outcome(name, result, words):
    assert tracing.outcome(name, result) == words


def test_the_prompt_version_is_8_characters_and_changes_with_one_word():
    assert len(tracing.prompt_version("Be kind.")) == 8
    assert tracing.prompt_version("Be kind.") != tracing.prompt_version("Be calm.")


# --------------------------------------------------------------------------
# Cost, worked out by our code
# --------------------------------------------------------------------------

def test_cost_comes_from_the_prices_in_config_including_cache_tokens():
    # Sonnet 5.5 per million tokens: $2 input, $10 output, $0.10 cache read, $2.50 cache write
    cost = tracing.cost_of({"input": 1_000_000, "output": 100_000, "cache_read": 2_000_000, "cache_write": 400_000})
    assert cost["by_type_usd"] == pytest.approx({"input": 2.0, "output": 1.0, "cache_read": 0.2, "cache_write": 1.0})
    assert cost["usd"] == pytest.approx(4.2) and cost["gbp"] == pytest.approx(4.2 * 0.7526)


def test_every_kind_of_token_is_read_from_the_response():
    usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=3000,
                            cache_creation_input_tokens=None)              # the API can send None
    call = tracing.measure(SimpleNamespace(stop_reason="end_turn", usage=usage), time.monotonic())
    assert call["tokens"] == {"input": 1000, "output": 500, "cache_read": 3000, "cache_write": 0}
    assert call["cost_usd"] == pytest.approx(0.002 + 0.005 + 0.0003) and call["latency_ms"] >= 0


# --------------------------------------------------------------------------
# A tracing failure never breaks a conversation
# --------------------------------------------------------------------------

class BrokenLangfuse:
    """A Langfuse client that fails at the point the test chooses."""

    def __init__(self, fails_at):
        self.fails_at = fails_at

    def start_as_current_observation(self, **fields):
        if self.fails_at == "start":
            raise RuntimeError("Langfuse is down")
        return nullcontext(self)                # the observation is this object

    def update(self, **fields):
        if self.fails_at == "update":
            raise RuntimeError("Langfuse is down")

    def create_event(self, **fields):
        pass


@pytest.mark.parametrize("fails_at", ["start", "update"])
def test_a_tracing_error_never_breaks_the_turn_and_warns_once(fails_at, monkeypatch, caplog, fresh_db, email_for):
    monkeypatch.setattr(tracing, "_client", BrokenLangfuse(fails_at))
    monkeypatch.setattr(tracing, "_looked", True)

    reply = turn(scripted(asks_for("lookup_booking", booking_ref=ANPR, email=email_for(ANPR)),
                          says("Found it.")), "Where's my space?")

    assert reply == "Found it."
    warnings = [record for record in caplog.records if record.name == "agent.tracing"]
    assert len(warnings) == 1 and "Langfuse is down" in warnings[0].getMessage()
    assert not tracing.enabled()                # it switched itself off
