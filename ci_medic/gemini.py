"""Google Gemini as the model behind the agent. Its free tier is what makes the project free to run.

The loop keeps its history in one format: assistant turns are whatever the provider returned, and
tool results are plain dicts. This module translates that history for the Gemini SDK.
"""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

from google import genai
from google.genai import errors, types

from .llm import INVALID_TURN, ModelError, RateLimited, ToolCall, Turn, Unavailable, cost
from .models import Usage

# Gemini has no level above high.
THINKING = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "HIGH", "max": "HIGH"}
RETRY_CODES = {408, 429, 500, 502, 503, 504}
BAD_OUTPUT = {"MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "MALFORMED_RESPONSE"}
MAX_TRIES = 9  # about 8 minutes of waiting in total
MAX_WAIT = 90.0


class GeminiModel:
    def __init__(
        self,
        model: str,
        effort: str = "medium",
        rpm: float = 12,
        client: genai.Client | None = None,
        sleep=time.sleep,
    ):
        key = os.environ.get("GEMINI_API_KEY")
        if client is None and not key:
            raise ValueError(
                "GEMINI_API_KEY is not set. Create a free key at https://aistudio.google.com/apikey"
            )
        self.model = model
        self.effort = effort
        self.client = client or genai.Client(
            api_key=key, http_options=types.HttpOptions(timeout=300_000)
        )
        self._interval = 60 / rpm
        self._next_call = 0.0
        self._sleep = sleep

    def step(self, system: str, tools: list[dict], messages: list[dict]) -> Turn:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[_declaration(t) for t in tools])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=THINKING[self.effort]),
            max_output_tokens=16_000,
        )
        response = self._generate(_contents(messages), config)
        usage = self._usage(response.usage_metadata)
        if not response.candidates:
            raise ModelError("Gemini blocked the request")
        candidate = response.candidates[0]
        reason = candidate.finish_reason.name if candidate.finish_reason else "OTHER"
        content = candidate.content
        if reason in BAD_OUTPUT or (reason == "STOP" and not (content and content.parts)):
            return Turn(None, INVALID_TURN, usage=usage)
        if reason != "STOP":
            return Turn(content, reason.lower(), usage=usage)
        calls = []
        for part in content.parts:
            if call := part.function_call:
                call.id = call.id or f"call_{uuid.uuid4().hex[:12]}"
                calls.append(ToolCall(call.id, call.name or "", _integers(call.args or {})))
        return Turn(content, "tool_use" if calls else "end_turn", tuple(calls), usage)

    def _generate(self, contents: list[types.Content], config: types.GenerateContentConfig):
        """Send one request. Wait out per-minute limits, but stop at once on a daily limit."""
        for attempt in range(1, MAX_TRIES + 1):
            # Refused requests can count against the quota, so stay below the limit up front.
            self._sleep(max(self._next_call - time.monotonic(), 0))
            self._next_call = time.monotonic() + self._interval
            wait = min(5.0 * 2 ** (attempt - 1), MAX_WAIT)
            try:
                return self.client.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
            except errors.APIError as exc:
                if exc.code == 429:
                    _raise_if_waiting_is_useless(exc, self.model)
                    wait = max(wait, min(_retry_delay(exc), MAX_WAIT))
                if exc.code not in RETRY_CODES:
                    raise ModelError(f"Gemini API error {exc.code}: {exc.message}") from exc
                if attempt == MAX_TRIES:
                    kind = RateLimited if exc.code == 429 else Unavailable
                    raise kind(f"Gemini API error {exc.code} after {attempt} tries") from exc
            except Exception as exc:
                # The SDK lets errors from its HTTP library through, and which one it is varies.
                if not type(exc).__module__.startswith(("httpx", "httpcore", "requests")):
                    raise
                if attempt == MAX_TRIES:
                    raise Unavailable("could not reach the Gemini API") from exc
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _usage(self, raw: types.GenerateContentResponseUsageMetadata | None) -> Usage:
        usage = Usage(calls=1)
        if raw:
            usage.cache_read_tokens = raw.cached_content_token_count or 0
            usage.input_tokens = (raw.prompt_token_count or 0) - usage.cache_read_tokens
            usage.output_tokens = (raw.candidates_token_count or 0) + (
                raw.thoughts_token_count or 0
            )
        usage.cost_usd = cost(self.model, usage)
        return usage


def _declaration(tool: dict) -> types.FunctionDeclaration:
    schema = tool["input_schema"] if tool["input_schema"]["properties"] else None
    return types.FunctionDeclaration(
        name=tool["name"], description=tool["description"], parameters_json_schema=schema
    )


def _contents(messages: list[dict]) -> list[types.Content]:
    contents = []
    names: dict[str, str] = {}
    for message in messages:
        content = message["content"]
        if message["role"] == "assistant":
            # Unchanged, because it carries thought signatures that the API checks.
            contents.append(content)
            names |= {
                p.function_call.id: p.function_call.name for p in content.parts if p.function_call
            }
        elif isinstance(content, str):
            contents.append(types.Content(role="user", parts=[types.Part(text=content)]))
        else:
            parts = [
                types.Part(
                    function_response=types.FunctionResponse(
                        id=item["tool_use_id"],
                        name=names[item["tool_use_id"]],
                        response={"error" if item.get("is_error") else "output": item["content"]},
                    )
                )
                for item in content
            ]
            contents.append(types.Content(role="user", parts=parts))
    return contents


def _integers(args: dict[str, Any]) -> dict[str, Any]:
    """Undo `1` arriving as `1.0`, which JSON number handling can cause."""
    return {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in args.items()}


def _details(exc: errors.APIError) -> list[dict]:
    body = exc.details if isinstance(exc.details, dict) else {}
    error = body.get("error", body)
    details = error.get("details", []) if isinstance(error, dict) else []
    return [d for d in details if isinstance(d, dict)] if isinstance(details, list) else []


def _raise_if_waiting_is_useless(exc: errors.APIError, model: str) -> None:
    for detail in _details(exc):
        for violation in detail.get("violations", []):
            if str(violation.get("quotaValue")) == "0":
                raise ModelError(f"{model} is not available on the free tier") from exc
            if "PerDay" in str(violation.get("quotaId")):
                raise RateLimited(
                    f"the daily limit for {model} is used up "
                    f"({violation.get('quotaValue', '?')} requests); it resets at midnight Pacific"
                ) from exc


def _retry_delay(exc: errors.APIError) -> float:
    for detail in _details(exc):
        try:
            return float(str(detail["retryDelay"]).removesuffix("s"))
        except (KeyError, ValueError):
            continue
    return 0.0
