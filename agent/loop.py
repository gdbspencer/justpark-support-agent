"""The agent loop: one driver message in, one reply out.

One turn, step by step:
  1. Send the model the system prompt, the tool definitions and the whole conversation.
  2. If the model asks for a tool, OUR code runs it and sends the result back.
  3. Repeat until the model answers in words, or we've made MAX_TURNS model calls.

The model never touches the database. It can only ask for a tool by name;
registry.run_tool decides what actually runs.
"""

import json
import time

import anthropic

from agent import config
from agent.tools.registry import run_tool, tool_definitions

FALLBACK = "Sorry, I'm having trouble with that. Let me get a colleague to help."
APOLOGY = "Sorry, something went wrong on our side. Please try again in a moment."
REFUSAL = "Sorry, I can't help with that here. Let me get a colleague to help."
RETRY_WAIT_SECONDS = 2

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


def run_turn(messages, client=None, on_event=ignore):
    """Reply to the driver's latest message.

    `messages` is the whole conversation so far, ending with the driver's message.
    Every step of this turn is appended to it, so the next turn has the full history.
    """
    client = client or default_client()

    for _ in range(config.MAX_TURNS):
        response = call_model(client, messages, on_event)

        # Three ways a call can end without a usable reply. Each gets a polite canned answer.
        if response is None:                              # the API failed, even after a retry
            return finish(messages, APOLOGY, on_event)
        if response.stop_reason == "refusal":             # a safety check declined the request
            on_event("error", message="model refused the request")
            return finish(messages, REFUSAL, on_event)
        if response.stop_reason == "max_tokens":          # reply was cut off part-way through
            on_event("error", message="reply hit max_tokens")
            return finish(messages, FALLBACK, on_event)

        # Keep the model's reply exactly as it came back, including any thinking blocks.
        # The API needs the history unchanged to carry the model's reasoning forward.
        messages.append({"role": "assistant", "content": response.content})

        # No tool requested: the model has answered in words, so the turn is over.
        if response.stop_reason != "tool_use":
            text = "\n".join(b.text for b in response.content if b.type == "text").strip()
            on_event("assistant", text=text or FALLBACK)
            return text or FALLBACK

        # The model asked for one or more tools. Run each one and collect the results.
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            on_event("tool_call", name=block.name, input=block.input)
            result, is_error = run_tool(block.name, block.input)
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
    return finish(messages, FALLBACK, on_event)


def call_model(client, messages, on_event):
    """One request to the Messages API. Retries once on rate-limit or overload errors."""
    for attempt in (1, 2):
        try:
            return client.messages.create(
                model=config.MODEL,
                max_tokens=config.MAX_TOKENS,
                output_config={"effort": config.EFFORT},
                system=system_prompt(),
                tools=tool_definitions(),
                messages=messages,
            )
        except (anthropic.RateLimitError, anthropic.OverloadedError) as error:
            # Temporary: the API is busy. Wait a moment and try once more.
            on_event("error", message=f"{type(error).__name__} on attempt {attempt}")
            if attempt == 1:
                time.sleep(RETRY_WAIT_SECONDS)
        except anthropic.APIError as error:
            # Anything else (bad request, wrong key, no network) won't fix itself by retrying.
            on_event("error", message=f"{type(error).__name__}: {error}")
            return None
    return None


def finish(messages, text, on_event):
    """End the turn with a canned reply, adding it to the history so the conversation stays valid."""
    messages.append({"role": "assistant", "content": text})
    on_event("assistant", text=text)
    return text
