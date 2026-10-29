"""Prompt caching, tested offline: the markers each request carries, and that the cached
start of every request (the tools, then the system prompt) is byte-for-byte the same from
one conversation to the next. If that start ever changes, the cache misses silently: no
error, just a bigger bill. So a change to how the prompt or tools are built must keep
these tests passing.
"""

import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from types import SimpleNamespace

import pytest

from agent import config, loop, tracing
from agent.tools.registry import tool_definitions

ANPR = "JPB-6104478"            # test booking 3
MONTHLY = "JPB-8173625"         # test booking 7, an active monthly booking


class Recorder:
    """A stand-in for the Anthropic client: replies from a script and keeps every request."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.messages = self

    def create(self, **request):
        self.requests.append(request)
        return self.replies.pop(0)


def asks_for(name, **tool_input):
    return SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="tool_use", id=f"toolu_{name}", name=name, input=tool_input)])


def says(text):
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def requests_for(turns):
    """Play a conversation and return every request it sent. `turns` is a list of
    (the driver's message, the model's scripted replies in that turn)."""
    client = Recorder([reply for _, replies in turns for reply in replies])
    messages = []
    for text, _ in turns:
        messages.append({"role": "user", "content": text})
        loop.run_turn(messages, client=client)
    return client.requests


def prefix(request):
    """The start of a request, which the cache matches first: the tools, then the system prompt."""
    return json.dumps({"tools": request["tools"], "system": request["system"]})


def markers(value):
    """How many cache_control markers a request carries, however deeply nested."""
    if isinstance(value, dict):
        return ("cache_control" in value) + sum(markers(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return sum(markers(item) for item in value)
    if hasattr(value, "__dict__"):              # content blocks from the (fake) API
        return markers(vars(value))
    return 0


def test_one_marker_caches_the_tools_and_prompt_and_another_the_conversation():
    (request,) = requests_for([("How do I appeal a parking fine?", [says("Here's how.")])])
    (system,) = request["system"]
    assert system["cache_control"] == {"type": "ephemeral"}     # caches the tools too: they come first
    assert request["cache_control"] == {"type": "ephemeral"}    # moves to the end of the conversation
    assert markers(request) == 2
    assert system["text"] == loop.system_prompt()               # the same words as before caching


def test_with_caching_off_no_marker_is_sent_anywhere(monkeypatch):
    monkeypatch.setattr(config, "PROMPT_CACHING", False)
    requests = requests_for([("Barrier won't open", [asks_for("search_kb", query="barrier won't open"),
                                                     says("Try the intercom.")])])
    assert len(requests) == 2 and all(markers(request) == 0 for request in requests)


def test_the_cached_start_is_identical_across_different_conversations(fresh_db, email_for):
    first = requests_for([
        (f"The barrier won't open. {ANPR}, {email_for(ANPR)}",
         [asks_for("lookup_booking", booking_ref=ANPR, email=email_for(ANPR)), says("Stop at the camera.")]),
    ])
    second = requests_for([
        ("How late can I cancel for free?", [asks_for("search_kb", query="cancel free"), says("24 hours before.")]),
        (f"Please cancel {MONTHLY}, {email_for(MONTHLY)}",
         [asks_for("lookup_booking", booking_ref=MONTHLY, email=email_for(MONTHLY)), says("It ends on the 18th.")]),
    ])
    (only,) = {prefix(request) for request in first + second}   # one prefix for every request in both
    today = date.today()
    # "Now" in the prompt is fixed; the real date must never appear, or the cache would reset daily.
    assert today.isoformat() not in only and f"{today.day} {today:%B %Y}" not in only


PREFIX_HASH_SCRIPT = """
import hashlib, json
from agent import loop
from agent.tools.registry import tool_definitions
prefix = json.dumps({"tools": tool_definitions(), "system": loop.system_blocks()})
print(hashlib.sha256(prefix.encode()).hexdigest())
"""


def prefix_hash_in_a_new_process(hash_seed):
    return subprocess.run([sys.executable, "-c", PREFIX_HASH_SCRIPT], cwd=config.ROOT, capture_output=True,
                          text=True, check=True, env={**os.environ, "PYTHONHASHSEED": hash_seed}).stdout.strip()


def test_the_cached_start_is_the_same_in_a_fresh_python_process():
    # Sets, and anything built from them, can change order between processes. The prefix mustn't.
    here = hashlib.sha256(json.dumps({"tools": tool_definitions(), "system": loop.system_blocks()}).encode())
    assert prefix_hash_in_a_new_process("1") == prefix_hash_in_a_new_process("2") == here.hexdigest()


def test_never_more_than_4_markers_even_after_many_turns():
    turns = [(f"Question {n} about parking", [asks_for("search_kb", query=f"parking question {n}"),
                                              says(f"Answer {n}.")]) for n in range(1, 8)]
    requests = requests_for(turns)
    assert len(requests) == 14
    assert all(markers(request) == 2 for request in requests)   # one fixed, one moving: they never pile up


def test_a_call_that_reads_the_cached_start_costs_a_fraction():
    # 4,900 tokens read from the cache, 600 new ones written to it, 50 after the last marker, 200 out
    cost = tracing.cost_of({"input": 50, "output": 200, "cache_read": 4900, "cache_write": 600})
    assert cost["by_type_usd"]["cache_read"] == pytest.approx(4900 * 0.10 / 1e6)    # $0.10 per million
    assert cost["by_type_usd"]["cache_write"] == pytest.approx(600 * 2.50 / 1e6)    # $2.50 per million
    assert cost["usd"] == pytest.approx(0.00409)
    same_call_without_caching = tracing.cost_of({"input": 5550, "output": 200, "cache_read": 0, "cache_write": 0})
    assert same_call_without_caching["usd"] == pytest.approx(0.0131)
