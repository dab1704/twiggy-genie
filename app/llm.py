"""Talks to the AI models: Gemini first, then Gemini lite, then Groq. Plain HTTP, no SDK.

All three speak the "OpenAI-compatible chat" format. Keys come only from the environment and are
never logged or returned.

Thought signatures: Gemini attaches a signature to its tool calls and refuses the next request if
it is not sent back. So we keep each tool call exactly as it arrived. When switching provider:
  - to Groq: the extra Gemini fields are removed (only the standard ones are sent)
  - to Gemini, for a tool call that Groq made: Google's documented "skip the check" value is added
"""
import os
import time

import httpx

TIMEOUT_SECONDS = 20
SKIP_SIGNATURE = "skip_thought_signature_validator"

URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}
KEY_NAMES = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}


class LLMUnavailable(Exception):
    """No model could answer."""


def models() -> list[tuple[str, str]]:
    """(provider, model) in the order we try them. Read each time, so env changes apply."""
    return [
        ("gemini", os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"),
        ("gemini", os.environ.get("GEMINI_FALLBACK_MODEL") or "gemini-3.1-flash-lite"),
        ("groq", os.environ.get("GROQ_MODEL") or "openai/gpt-oss-120b"),
    ]


def http_client() -> httpx.AsyncClient:
    """Tests replace this function, so they never reach a real model."""
    return httpx.AsyncClient(timeout=TIMEOUT_SECONDS)


def messages_for(provider: str, messages: list[dict]) -> list[dict]:
    """A copy of the messages that this provider will accept. "_provider" is our own note."""
    ready = []
    for message in messages:
        made_by = message.get("_provider")
        copy = {key: value for key, value in message.items() if key in ("role", "content", "tool_calls", "tool_call_id")}
        calls = copy.get("tool_calls")
        if calls and provider == "groq":
            copy["tool_calls"] = [{"id": c["id"], "type": "function", "function": c["function"]} for c in calls]
        elif calls and made_by != "gemini":
            # Only the first call of a step needs a signature.
            first = {**calls[0], "extra_content": {"google": {"thought_signature": SKIP_SIGNATURE}}}
            copy["tool_calls"] = [first, *calls[1:]]
        ready.append(copy)
    return ready


class Turn:
    """The model calls made while answering ONE user message."""

    def __init__(self, max_calls: int = 8):
        self.max_calls = max_calls
        self.records: list[dict] = []  # one per HTTP call, saved to the database for the evals
        self.failed: set[str] = set()  # models that already failed for this message are not tried again

    async def ask(self, messages: list[dict], tools: list[dict]) -> dict:
        """One reply: {"role": "assistant", "content": ..., "tool_calls": [...]}."""
        async with http_client() as http:
            for provider, model in models():
                key = os.environ.get(KEY_NAMES[provider])
                if not key or model in self.failed:
                    continue
                if len(self.records) >= self.max_calls:
                    break
                message = await self._one_call(http, provider, model, key, messages, tools)
                if message is not None:
                    return message
                self.failed.add(model)
        raise LLMUnavailable()

    async def _one_call(self, http, provider, model, key, messages, tools) -> dict | None:
        """None means "this one failed, try the next": 429, 5xx, timeout, or any other bad answer."""
        record = {"model": model, "status": "error", "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0}
        self.records.append(record)
        started = time.monotonic()
        body = {"model": model, "messages": messages_for(provider, messages), "tools": tools}
        try:
            response = await http.post(URLS[provider], json=body, headers={"Authorization": f"Bearer {key}"})
            record["status"] = str(response.status_code)
            if response.status_code != 200:
                return None
            data = response.json()
            message = data["choices"][0]["message"]
            usage = data.get("usage") or {}
            record["prompt_tokens"] = usage.get("prompt_tokens") or 0
            record["completion_tokens"] = usage.get("completion_tokens") or 0
        except httpx.TimeoutException:
            record["status"] = "timeout"
            return None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            return None
        finally:
            record["latency_ms"] = int((time.monotonic() - started) * 1000)

        reply = {"role": "assistant", "content": message.get("content"), "_provider": provider}
        if message.get("tool_calls"):
            reply["tool_calls"] = message["tool_calls"]  # kept exactly as received (signatures)
        return reply
