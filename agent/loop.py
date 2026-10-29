"""The agent loop: one driver message in, one reply out.

One turn, step by step:
  1. Send the model the system prompt, the tool definitions and the whole conversation.
  2. If the model asks for a tool, OUR code runs it and sends the result back.
  3. Repeat until the model answers in words, or we've made MAX_TURNS model calls.
  4. If the loop has to give up, the code itself passes the conversation to a person,
     and the reply only promises what actually happened.

The model never touches the database. It can only ask for a tool by name;
registry.run_tool decides what actually runs.

With tracing on, each turn is also recorded in Langfuse: see agent/tracing.py.
"""

import json
import time

import anthropic

from agent import config, tracing
from agent.tools.escalation import SUMMARY_LIMIT, escalate_to_human
from agent.tools.registry import run_tool, tool_definitions

APOLOGY = "Sorry, something went wrong on our side. Please try again in a moment."
# When the loop gives up, the code escalates first, then says only what happened.
PASSED_ON = ("Sorry, I'm having trouble with that, so I've passed this to a colleague. "
             "Your reference is {ticket}, and someone will be in touch {reply_time}.")
REFUSED_PASSED_ON = ("Sorry, I can't help with that here, so I've passed this to a colleague. "
                     "Your reference is {ticket}, and someone will be in touch {reply_time}.")
NOT_PASSED_ON = ("Sorry, I'm having trouble with that and couldn't pass it to a colleague just now. "
                 "Please try again in a moment.")
REFUSED_NOT_PASSED_ON = ("Sorry, I can't help with that here, and I couldn't pass it to a colleague "
                         "just now. Please try again in a moment.")
RETRY_WAIT_SECONDS = 2
# Automatic tickets are "high" (within 2 hours): the driver was left without an answer
# mid-conversation, and the code can't tell how serious the topic was. (George, 27 October)
AUTO_ESCALATION_URGENCY = "high"
# Tools whose success proves the driver gave a matching booking reference and email.
BOOKING_TOOLS = {"lookup_booking", "cancel_booking", "issue_refund", "update_vehicle"}

_client = None


def default_client():
    """The real API client, created the first time it's needed."""
    global _client
    if _client is None:
        # max_retries=0 turns off the SDK's silent retries; call_model retries once, visibly.
        _client = anthropic.Anthropic(max_retries=0)
    return _client


def system_prompt():
    """agent/prompts/system.md with the fixed "now" filled in."""
    now = config.NOW
    return config.SYSTEM_PROMPT_PATH.read_text().replace(
        "{{NOW}}", f"{now:%A} {now.day} {now:%B %Y, %H:%M}")   # e.g. Monday 5 October 2026, 10:00


def ignore(kind, **details):
    """Default event handler: do nothing. chat.py passes one that prints and logs."""


def run_turn(messages, client=None, on_event=ignore, conversation_id=None, source="chat", labels=None):
    """Reply to the driver's latest message.

    `messages` is the whole conversation so far, ending with the driver's message.
    Every step of this turn is appended to it, so the next turn has the full history.
    With tracing on, the turn becomes one trace in the conversation's session; `source`
    ("chat", "demo" or "eval") becomes its tag, and `labels` (such as an eval's case id)
    are added to its metadata.
    """
    client = client or default_client()
    with tracing.turn(conversation_id, source, last_driver_message(messages), system_prompt(), labels) as trace:
        reply, ending = respond(messages, client, on_event)
        trace.finish(reply, ending)
    return reply


def respond(messages, client, on_event):
    """The loop itself. Returns the reply and how the turn ended: "answered", or why it
    couldn't be ("api_error", "refusal", "max_tokens", "no_text" or "max_turns_hit")."""
    new_from = len(messages) - 1          # the driver's message: earlier turns were traced already

    for _ in range(config.MAX_TURNS):
        response = call_model(client, messages, on_event, new_messages=messages[new_from:])

        # Ways a call can end without a usable reply. Nothing broken is added to the history.
        if response is None:                              # the API failed, even after a retry:
            return finish(messages, APOLOGY, on_event), "api_error"   # no ticket, just try again
        if response.stop_reason == "refusal":             # a safety check declined the request
            on_event("error", message="model refused the request")
            return give_up(messages, "refusal", on_event), "refusal"
        if response.stop_reason == "max_tokens":          # reply was cut off part-way through
            on_event("error", message="reply hit max_tokens")
            return give_up(messages, "max_tokens", on_event), "max_tokens"

        text = "\n".join(b.text for b in response.content if b.type == "text").strip()
        wants_tools = response.stop_reason == "tool_use"
        if not wants_tools and not text:                  # finished, but said nothing
            on_event("error", message="reply had no text")
            return give_up(messages, "no_text", on_event), "no_text"

        # Keep the model's reply exactly as it came back, including any thinking blocks.
        # The API needs the history unchanged to carry the model's reasoning forward.
        messages.append({"role": "assistant", "content": response.content})
        new_from = len(messages)          # the reply is this call's output, not the next call's input

        # No tool requested: the model has answered in words, so the turn is over.
        if not wants_tools:
            on_event("assistant", text=text)
            return text, "answered"

        # The model asked for one or more tools. Run each one and collect the results.
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            on_event("tool_call", name=block.name, input=block.input)
            with tracing.tool_call(block.name, block.input) as span:
                result, is_error = run_tool(block.name, block.input)
                span.record(result, is_error)
            on_event("tool_result", name=block.name, result=result, is_error=is_error)
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,           # ties this result to the model's request
                "content": json.dumps(result),
                "is_error": is_error,              # tells the model the tool didn't succeed
            })
        # All the results go back together, as one "user" message, and we loop again.
        messages.append({"role": "user", "content": results})

    # MAX_TURNS model calls and still no answer: stop, rather than loop (and spend) forever.
    on_event("max_turns_hit", max_turns=config.MAX_TURNS)
    tracing.event("max_turns_hit", max_turns=config.MAX_TURNS)
    return give_up(messages, "max_turns_hit", on_event), "max_turns_hit"


def call_model(client, messages, on_event, new_messages=()):
    """One request to the Messages API. Retries once on rate-limit or overload errors."""
    for attempt in (1, 2):
        try:
            return request(client, messages, on_event, new_messages)
        except (anthropic.RateLimitError, anthropic.OverloadedError) as error:
            # Temporary: the API is busy. Wait a moment and try once more.
            on_event("error", message=f"{type(error).__name__} on attempt {attempt}")
            if attempt == 1:
                tracing.event("api_retry", error=type(error).__name__)
                time.sleep(RETRY_WAIT_SECONDS)
        except anthropic.APIError as error:
            # Anything else (bad request, wrong key, no network) won't fix itself by retrying.
            on_event("error", message=f"{type(error).__name__}: {error}")
            return None
    return None


def request(client, messages, on_event, new_messages):
    """Send the conversation to the model once. Its tokens, latency and cost are traced as a
    generation, and also reported as a "model_call" event, so the logs keep our own record."""
    with tracing.model_call(new_messages) as generation:
        started = time.monotonic()
        response = client.messages.create(
            model=config.MODEL,
            max_tokens=config.MAX_TOKENS,
            output_config={"effort": config.EFFORT},
            system=system_blocks(),
            tools=tool_definitions(),
            messages=messages,
            **conversation_caching(),
        )
        call = tracing.measure(response, started)
        generation.record(response, call)
    on_event("model_call", **call)
    return response


# Prompt caching (config.PROMPT_CACHING). The API reads a request in the order tools,
# system, messages, and can reuse any start of it that it has seen in the last 5 minutes,
# but only if every byte matches. "ephemeral" is the 5-minute cache.

def system_blocks():
    """The system prompt as a content block. With caching on, its marker caches everything
    up to and including it: the tool definitions, which come first, and the prompt itself."""
    block = {"type": "text", "text": system_prompt()}
    if config.PROMPT_CACHING:
        block["cache_control"] = {"type": "ephemeral"}
    return [block]


def conversation_caching():
    """With caching on, a second marker at the top of the request: the API moves it to the
    end of the conversation each time, so every call reads what the call before it wrote."""
    return {"cache_control": {"type": "ephemeral"}} if config.PROMPT_CACHING else {}


def give_up(messages, reason, on_event):
    """The loop can't finish. Escalate to a person in code, then say only what actually happened."""
    try:
        ticket = escalate_to_human(**automatic_escalation(messages, reason))
    except Exception as error:      # e.g. the database is unavailable: the chat must not crash
        ticket = {"error": f"{type(error).__name__}: {error}"}

    refused = reason == "refusal"
    if "error" in ticket:
        on_event("error", message=f"automatic escalation failed: {ticket['error']}")
        tracing.event("automatic_hand_off_failed", reason=reason, error=ticket["error"])
        text = REFUSED_NOT_PASSED_ON if refused else NOT_PASSED_ON
    else:
        on_event("auto_escalation", reason=reason, ticket=ticket["ticket"])
        tracing.event("automatic_hand_off", reason=reason, ticket=ticket["ticket"])
        text = (REFUSED_PASSED_ON if refused else PASSED_ON).format(
            ticket=ticket["ticket"], reply_time=ticket["expected_response"])
    return finish(messages, text, on_event)


def automatic_escalation(messages, reason):
    """The ticket the code writes by itself: why it gave up, and the driver's last words."""
    opening = (f"Automatic escalation: the assistant couldn't finish this conversation "
               f"(reason: {reason}). Driver's last message: '")
    last_words = last_driver_message(messages)
    room = SUMMARY_LIMIT - len(opening) - len("'.")
    if len(last_words) > room:
        last_words = last_words[:room - 1] + "…"
    details = {"category": "other", "urgency": AUTO_ESCALATION_URGENCY,
               "summary": f"{opening}{last_words}'."}
    booking = last_verified_booking(messages)
    if booking:
        details["booking_ref"], details["email"] = booking
    return details


def last_driver_message(messages):
    """The driver's most recent words. (Tool results also travel as "user" messages, so skip those.)"""
    for message in reversed(messages):
        if message["role"] == "user" and isinstance(message["content"], str):
            return message["content"]
    return ""


def last_verified_booking(messages):
    """(booking_ref, email) from the most recent booking tool call that succeeded, or None."""
    failed_calls = set()
    for message in messages:
        if message["role"] == "user" and isinstance(message["content"], list):
            for result in message["content"]:
                if result.get("is_error"):
                    failed_calls.add(result["tool_use_id"])

    for message in reversed(messages):
        if message["role"] != "assistant" or isinstance(message["content"], str):
            continue
        for block in reversed(message["content"]):
            if block.type == "tool_use" and block.name in BOOKING_TOOLS and block.id not in failed_calls:
                return block.input.get("booking_ref"), block.input.get("email")
    return None


def finish(messages, text, on_event):
    """End the turn with a canned reply, adding it to the history so the conversation stays valid."""
    messages.append({"role": "assistant", "content": text})
    on_event("assistant", text=text)
    return text
