"""The model behind the agent. The loop only needs `Model`, so tests can script one."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from .models import Usage

DEFAULT_MODEL = "claude-opus-5-6"

# USD per million tokens: input, cache read, output. Checked December 2026; see
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-6": (4.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-opus-4-8": (5.00, 0.50, 25.00),
    "claude-sonnet-5-6": (2.00, 0.10, 10.00),
    "claude-sonnet-5": (2.00, 0.20, 10.00),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
}
CACHE_WRITE = 1.25  # relative to the input price, for the 5-minute cache


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class Turn:
    content: Any  # passed back to the model unchanged
    stop_reason: str
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)


class ModelError(RuntimeError):
    pass


class Model(Protocol):
    def step(self, system: str, tools: list[dict], messages: list[dict]) -> Turn: ...


def cost(model: str, usage: Usage) -> float:
    """An estimate at list price. Unknown models use the highest price in the table."""
    price_in, price_read, price_out = PRICES.get(model, max(PRICES.values()))
    return (
        usage.input_tokens * price_in
        + usage.cache_write_tokens * price_in * CACHE_WRITE
        + usage.cache_read_tokens * price_read
        + usage.output_tokens * price_out
    ) / 1_000_000


class ClaudeModel:
    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium", client=None):
        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()

    def step(self, system: str, tools: list[dict], messages: list[dict]) -> Turn:
        extra: dict[str, Any] = {}
        if not self.model.startswith("claude-haiku"):
            # If a safety classifier declines, the API retries on another model in the same call.
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16_000,
                system=system,
                tools=tools,
                messages=messages,
                output_config={"effort": self.effort},
                cache_control={"type": "ephemeral"},
                **extra,
            )
        except anthropic.AuthenticationError as exc:
            raise ModelError("the API rejected the credentials") from exc
        except anthropic.RateLimitError as exc:
            raise ModelError("still rate limited after retries") from exc
        except anthropic.APIStatusError as exc:
            raise ModelError(f"API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("could not reach the API") from exc
        except (anthropic.AnthropicError, TypeError) as exc:  # e.g. no credentials configured
            raise ModelError(str(exc)) from exc

        raw = response.usage
        usage = Usage(
            input_tokens=raw.input_tokens,
            output_tokens=raw.output_tokens,
            cache_write_tokens=raw.cache_creation_input_tokens or 0,
            cache_read_tokens=raw.cache_read_input_tokens or 0,
            calls=1,
        )
        usage.cost_usd = cost(response.model, usage)
        calls = tuple(
            ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"
        )
        return Turn(response.content, response.stop_reason or "", calls, usage)
