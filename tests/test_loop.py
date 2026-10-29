"""The agent loop, tested with a fake API client: no network, no cost, same result every time.

Every test gets its own copy of the seeded database, because the loop now writes an
escalation when it gives up. data/store.db is never touched.
"""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from agent import config, db, loop
from agent.tools.registry import tool_definitions

ANPR = "JPB-6104478"


# --------------------------------------------------------------------------
# A fake client. It has the same shape as the real one (client.messages.create)
# but returns scripted replies, and remembers every request it was sent.
# --------------------------------------------------------------------------

class FakeMessages:
    def __init__(self, script):
        self.script = script          # function: call number (1, 2, ...) -> response, or an exception
        self.requests = []

    def create(self, **request):
        # Copy the messages list: the loop keeps appending to the real one afterwards.
        self.requests.append({**request, "messages": list(request["messages"])})
        reply = self.script(len(self.requests))
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeClient:
    def __init__(self, script):
        self.messages = FakeMessages(script)


def asks_for_tool(call_number, name="lookup_booking", tool_input=None):
    tool_input = tool_input if tool_input is not None else {"booking_ref": ANPR, "email": "x@example.com"}
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", id=f"toolu_{call_number}", name=name, input=tool_input)])


def says(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def api_error(error_class, status):
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    return error_class("test error", response=response, body=None)


def run(script, text="How do I get in?"):
    """Run one turn against a fake client. Returns (reply, events, client, messages)."""
    events = []
    client = FakeClient(script)
    messages = [{"role": "user", "content": text}]
    reply = loop.run_turn(messages, client=client, on_event=lambda kind, **d: events.append((kind, d)))
    return reply, events, client, messages


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(loop, "RETRY_WAIT_SECONDS", 0)


@pytest.fixture(autouse=True)
def own_database(fresh_db):
    """A private copy of the seeded database for every loop test."""
    return fresh_db


def escalations():
    return db.fetch_all("SELECT * FROM escalations ORDER BY escalation_id")


# --------------------------------------------------------------------------
# MAX_TURNS, and giving up honestly
# --------------------------------------------------------------------------

def test_max_turns_stops_the_loop_and_escalates_for_real():
    reply, events, client, messages = run(asks_for_tool)       # a model that never stops asking

    assert len(client.messages.requests) == config.MAX_TURNS == 8
    (row,) = escalations()                                       # a real ticket, not just words
    ticket = f"ESC-{row['escalation_id']}"
    assert (row["category"], row["urgency"]) == ("other", "high") and "max_turns_hit" in row["summary"]
    assert (row["booking_ref"], row["driver_id"]) == (None, None)  # every lookup failed, so no booking
    assert reply == loop.PASSED_ON.format(ticket=ticket, reply_time="within 2 hours")
    assert [kind for kind, _ in events].count("max_turns_hit") == 1
    assert ("auto_escalation", {"reason": "max_turns_hit", "ticket": ticket}) in events
    assert messages[-1] == {"role": "assistant", "content": reply}


def test_a_refusal_escalates_with_the_refusal_wording():
    reply, _, _, messages = run(lambda n: says("", stop_reason="refusal"))
    (row,) = escalations()
    assert "refusal" in row["summary"] and reply.startswith("Sorry, I can't help with that here, so I've passed")
    assert f"ESC-{row['escalation_id']}" in reply and messages[-1]["content"] == reply


def test_a_cut_off_reply_escalates():
    reply, _, _, _ = run(lambda n: says("Half a sen", stop_reason="max_tokens"))
    (row,) = escalations()
    assert "max_tokens" in row["summary"] and f"ESC-{row['escalation_id']}" in reply


def test_a_reply_with_no_text_escalates_and_is_recorded():
    reply, _, _, messages = run(lambda n: says(""))
    (row,) = escalations()
    assert "no_text" in row["summary"]
    # the empty reply isn't kept, and the canned reply is, so the history stays honest
    assert messages == [{"role": "user", "content": "How do I get in?"}, {"role": "assistant", "content": reply}]


def test_the_ticket_is_linked_to_a_booking_verified_earlier(email_for):
    script = lambda n: asks_for_tool(n, tool_input={"booking_ref": ANPR, "email": email_for(ANPR)}) if n == 1 \
        else says("Half a sen", stop_reason="max_tokens")
    run(script)
    (row,) = escalations()
    driver_id = db.fetch_one("SELECT driver_id FROM bookings WHERE booking_ref = ?", (ANPR,))["driver_id"]
    assert (row["booking_ref"], row["driver_id"]) == (ANPR, driver_id)


def test_a_long_last_message_still_fits_the_600_character_summary():
    run(lambda n: says("", stop_reason="refusal"), text="Please help. " * 100)
    (row,) = escalations()
    assert len(row["summary"]) <= 600 and row["summary"].endswith("…'.")


def test_if_escalating_fails_the_reply_promises_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "missing" / "store.db")   # database unavailable
    reply, events, _, _ = run(lambda n: says("", stop_reason="refusal"))
    assert reply == loop.REFUSED_NOT_PASSED_ON                                    # no crash
    assert "passed this to a colleague" not in reply and "ESC-" not in reply     # no false promise
    assert any(kind == "error" and "automatic escalation failed" in d["message"] for kind, d in events)


# --------------------------------------------------------------------------
# Normal turns
# --------------------------------------------------------------------------

def test_tool_result_goes_back_to_the_model(email_for):
    script = lambda n: asks_for_tool(n, tool_input={"booking_ref": ANPR, "email": email_for(ANPR)}) if n == 1 \
        else says("Drive up to the camera and the barrier will lift.")
    reply, events, client, _ = run(script)

    assert reply == "Drive up to the camera and the barrier will lift."
    assert len(client.messages.requests) == 2
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]     # what the model saw
    assert result_block["type"] == "tool_result" and result_block["tool_use_id"] == "toolu_1"
    assert result_block["is_error"] is False
    assert json.loads(result_block["content"])["space"]["access_type"] == "barrier_anpr"
    # each API call is also reported as a model_call (tokens, latency, cost), for the logs
    assert [kind for kind, _ in events] == ["model_call", "tool_call", "tool_result", "model_call", "assistant"]
    assert escalations() == []


def test_wrong_email_reaches_the_model_as_an_error_with_no_details():
    script = lambda n: asks_for_tool(n) if n == 1 else says("I couldn't find that booking.")
    _, _, client, _ = run(script)
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]
    assert result_block["is_error"] is True
    assert json.loads(result_block["content"]) == {"error": "No booking found for that reference and email."}


def test_unknown_tool_is_an_error_result_not_a_crash():
    script = lambda n: asks_for_tool(n, name="list_all_bookings", tool_input={}) if n == 1 else says("Sorry.")
    reply, _, client, _ = run(script)
    assert reply == "Sorry."
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]
    assert result_block["is_error"] is True and "Unknown tool" in result_block["content"]


def test_request_has_model_prompt_tools_and_history():
    _, _, client, _ = run(lambda n: says("Hello!"))
    request = client.messages.requests[0]
    assert request["model"] == config.MODEL and request["max_tokens"] == config.MAX_TOKENS
    assert request["tools"] == tool_definitions()          # exactly the tools in the registry
    (system,) = request["system"]                          # one block, so it can carry a cache marker
    assert "Monday 5 October 2026, 10:00" in system["text"]
    assert request["messages"] == [{"role": "user", "content": "How do I get in?"}]


def test_system_prompt_is_under_900_words_and_mentions_the_prototype():
    prompt = loop.system_prompt()                       # counted with the date filled in, as the model sees it
    # Raised from 700 to 900 in spec 05 to make room for help-centre search and citation rules.
    # Keep this test: it stops the prompt quietly growing.
    assert len(prompt.split()) < 900
    assert "unofficial prototype" in prompt and "{{NOW}}" not in prompt


def test_the_old_general_questions_wording_hasnt_come_back():
    # A cheap guard only: it stops the old "a colleague will help with general questions" wording
    # returning. Whether the model really declines off-topic questions is checked by hand, and by evals later.
    assert "general questions" not in loop.system_prompt()


# --------------------------------------------------------------------------
# Errors from the API: apologise, retry once where it helps, never escalate
# --------------------------------------------------------------------------

def test_retries_once_after_a_rate_limit():
    script = lambda n: api_error(anthropic.RateLimitError, 429) if n == 1 else says("Hello!")
    reply, events, client, _ = run(script)
    assert reply == "Hello!" and len(client.messages.requests) == 2
    assert events[0][0] == "error"


def test_gives_up_politely_after_two_overloads_without_a_ticket():
    reply, _, client, messages = run(lambda n: api_error(anthropic.OverloadedError, 529))
    assert reply == loop.APOLOGY and len(client.messages.requests) == 2
    assert messages[-1] == {"role": "assistant", "content": loop.APOLOGY}
    assert escalations() == []                     # the driver can just try again


def test_other_errors_are_not_retried():
    reply, events, client, _ = run(lambda n: api_error(anthropic.BadRequestError, 400))
    assert reply == loop.APOLOGY and len(client.messages.requests) == 1
    assert events[0][0] == "error" and escalations() == []
