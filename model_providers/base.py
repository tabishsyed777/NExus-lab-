"""Provider-agnostic model interface.

All LLM access goes through this interface. Providers declare capabilities;
the router selects providers, enforces budgets, caches responses and tracks
cost. API keys are read from the environment only and never logged.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ModelRole(StrEnum):
    PLANNING = "planning"
    REASONING = "reasoning"
    LIGHTWEIGHT = "lightweight"
    CRITIQUE = "critique"
    SUMMARY = "summary"


class ProviderError(RuntimeError):
    """Raised by providers. ``retryable`` drives router retry policy."""

    def __init__(self, message: str, *, retryable: bool = False, code: str = "provider_error"):
        super().__init__(message)
        self.retryable = retryable
        self.code = code


class BudgetExceededError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelCapabilities:
    structured_output: bool = False
    streaming: bool = False
    local: bool = False
    max_context_tokens: int = 8192
    supports_tools: bool = False


@dataclass
class ChatMessage:
    role: str  # system | user | assistant
    content: str


@dataclass
class ModelRequest:
    messages: list[ChatMessage]
    temperature: float = 0.2
    max_tokens: int = 1024
    response_format: str = "text"  # text | json
    metadata: dict[str, Any] = field(default_factory=dict)

    def cache_key(self) -> str:
        import hashlib
        import json

        payload = {
            "messages": [(m.role, m.content) for m in self.messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": self.response_format,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass
class ModelResponse:
    text: str
    provider: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    cached: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


class ModelProvider(abc.ABC):
    provider_id: str = "base"

    @abc.abstractmethod
    def capabilities(self, model: str | None = None) -> ModelCapabilities: ...

    @abc.abstractmethod
    def complete(self, request: ModelRequest, model: str | None = None) -> ModelResponse: ...

    def available(self) -> bool:
        return True


def estimate_tokens(text: str) -> int:
    """Rough token estimate (4 chars/token); used only when a provider omits usage."""
    return max(1, len(text) // 4)
