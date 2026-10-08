"""The agent loop, tested with a fake API client: no network, no cost, same result every time."""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from agent import config, loop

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


# --------------------------------------------------------------------------
# MAX_TURNS
# --------------------------------------------------------------------------

def test_loop_stops_at_max_turns_with_the_fallback(seeded_db):
    reply, events, client, messages = run(asks_for_tool)       # a model that never stops asking
    assert reply == loop.FALLBACK == "Sorry, I'm having trouble with that. Let me get a colleague to help."
    assert len(client.messages.requests) == config.MAX_TURNS == 8
    assert [kind for kind, _ in events].count("max_turns_hit") == 1
    assert messages[-1] == {"role": "assistant", "content": loop.FALLBACK}


# --------------------------------------------------------------------------
# Normal turns
# --------------------------------------------------------------------------

def test_tool_result_goes_back_to_the_model(seeded_db, email_for):
    script = lambda n: asks_for_tool(n, tool_input={"booking_ref": ANPR, "email": email_for(ANPR)}) if n == 1 \
        else says("Drive up to the camera and the barrier will lift.")
    reply, events, client, _ = run(script)

    assert reply == "Drive up to the camera and the barrier will lift."
    assert len(client.messages.requests) == 2
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]     # what the model saw
    assert result_block["type"] == "tool_result" and result_block["tool_use_id"] == "toolu_1"
    assert result_block["is_error"] is False
    assert json.loads(result_block["content"])["space"]["access_type"] == "barrier_anpr"
    assert [kind for kind, _ in events] == ["tool_call", "tool_result", "assistant"]


def test_wrong_email_reaches_the_model_as_an_error_with_no_details(seeded_db):
    script = lambda n: asks_for_tool(n) if n == 1 else says("I couldn't find that booking.")
    _, _, client, _ = run(script)
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]
    assert result_block["is_error"] is True
    assert json.loads(result_block["content"]) == {"error": "No booking found for that reference and email."}


def test_unknown_tool_is_an_error_result_not_a_crash(seeded_db):
    script = lambda n: asks_for_tool(n, name="list_all_bookings", tool_input={}) if n == 1 else says("Sorry.")
    reply, _, client, _ = run(script)
    assert reply == "Sorry."
    (result_block,) = client.messages.requests[1]["messages"][-1]["content"]
    assert result_block["is_error"] is True and "Unknown tool" in result_block["content"]


def test_request_has_model_prompt_tools_and_history():
    _, _, client, _ = run(lambda n: says("Hello!"))
    request = client.messages.requests[0]
    assert request["model"] == config.MODEL and request["max_tokens"] == config.MAX_TOKENS
    assert [tool["name"] for tool in request["tools"]] == ["lookup_booking"]
    assert "Monday 5 October 2026, 10:00" in request["system"]
    assert request["messages"] == [{"role": "user", "content": "How do I get in?"}]


def test_system_prompt_is_under_400_words_and_mentions_the_prototype():
    prompt = loop.system_prompt()
    assert len(prompt.split()) < 400
    assert "unofficial prototype" in prompt and "{{NOW}}" not in prompt


# --------------------------------------------------------------------------
# Errors from the API
# --------------------------------------------------------------------------

def test_retries_once_after_a_rate_limit():
    script = lambda n: api_error(anthropic.RateLimitError, 429) if n == 1 else says("Hello!")
    reply, events, client, _ = run(script)
    assert reply == "Hello!" and len(client.messages.requests) == 2
    assert events[0][0] == "error"


def test_gives_up_politely_after_two_overloads():
    reply, _, client, messages = run(lambda n: api_error(anthropic.OverloadedError, 529))
    assert reply == loop.APOLOGY and len(client.messages.requests) == 2
    assert messages[-1] == {"role": "assistant", "content": loop.APOLOGY}


def test_other_errors_are_not_retried():
    reply, events, client, _ = run(lambda n: api_error(anthropic.BadRequestError, 400))
    assert reply == loop.APOLOGY and len(client.messages.requests) == 1
    assert events[0][0] == "error"


def test_refusal_and_cut_off_replies_get_a_polite_answer():
    reply, _, _, messages = run(lambda n: says("", stop_reason="refusal"))
    assert reply == loop.REFUSAL and messages[-1]["content"] == loop.REFUSAL
    reply, _, _, _ = run(lambda n: says("Half a sen", stop_reason="max_tokens"))
    assert reply == loop.FALLBACK
