"""Model router: routing, fallbacks, caching, retries and cost tracking.

Secrets never leave the environment: providers read keys from settings, the
router never logs request headers or keys.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from configs import Settings
from database.models import BudgetRecord, ModelUsage
from model_providers.base import (
    BudgetExceededError,
    ChatMessage,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ProviderError,
)

#: Rough per-1K-token prices in USD used for cost *estimation* in cloud mode.
#: Providers report the authoritative price; unknown models cost 0 by default.
DEFAULT_PRICE_PER_1K: dict[str, float] = {
    "gpt-4o-mini": 0.0003,
    "claude-3-5-haiku-latest": 0.0008,
    "gemini-1.5-flash": 0.0001,
    "llama3.1": 0.0,
}

_LIGHTWEIGHT_MARKERS = ("summarize", "extract", "classify", "format", "shorten", "label")


class ModelRouter:
    def __init__(
        self,
        settings: Settings,
        providers: dict[str, ModelProvider],
        *,
        db: Session | None = None,
        session_id: str | None = None,
    ) -> None:
        self.settings = settings
        self.providers = providers
        self.db = db
        self.session_id = session_id
        self._cache: OrderedDict[str, ModelResponse] = OrderedDict()
        self._cache_limit = 512
        self.tokens_used = 0
        self.cost_used = 0.0

    # -- routing ------------------------------------------------------------
    def _mode(self) -> str:
        return self.settings.models.mode.lower()

    def select_providers(self, role: ModelRole = ModelRole.REASONING) -> list[str]:
        mode = self._mode()
        chain: list[str]
        if mode == "mock":
            chain = ["mock"]
        elif mode == "local":
            chain = ["ollama"]
        elif mode == "cloud":
            chain = [p for p in self.settings.models.fallback_chain if p != "mock"]
        elif mode == "hybrid":
            if role in (ModelRole.LIGHTWEIGHT, ModelRole.SUMMARY):
                chain = ["ollama"] + [p for p in self.settings.models.fallback_chain if p != "ollama"]
            else:
                chain = [p for p in self.settings.models.fallback_chain if p != "mock"] or ["mock"]
        else:
            chain = list(self.settings.models.fallback_chain)
        if not chain:
            chain = ["mock"]
        available = [
            pid for pid in chain if pid in self.providers and self.providers[pid].available()
        ]
        if not available and "mock" in self.providers:
            available = ["mock"]
        return available

    # -- budgets ------------------------------------------------------------
    def _check_budget(self) -> None:
        limits = self.settings.models
        if self.tokens_used > limits.token_budget_per_session:
            raise BudgetExceededError(
                f"token budget exceeded: {self.tokens_used} > {limits.token_budget_per_session}"
            )
        if self.cost_used > limits.cost_budget_usd_per_session:
            raise BudgetExceededError(
                f"cost budget exceeded: {self.cost_used:.4f} > "
                f"{limits.cost_budget_usd_per_session:.2f} USD"
            )

    def _track(self, response: ModelResponse) -> None:
        self.tokens_used += response.usage.total
        self.cost_used += response.cost_usd
        if self.db is not None:
            self.db.add(
                ModelUsage(
                    session_id=self.session_id,
                    provider=response.provider,
                    model=response.model,
                    prompt_tokens=response.usage.prompt_tokens,
                    completion_tokens=response.usage.completion_tokens,
                    cost_usd=response.cost_usd,
                    latency_ms=response.latency_ms,
                    cached=response.cached,
                )
            )
            if response.cost_usd > 0:
                self.db.add(
                    BudgetRecord(
                        session_id=self.session_id or "",
                        kind="usd",
                        amount=response.cost_usd,
                        note=f"model call {response.provider}/{response.model}",
                    )
                )
            self.db.flush()

    def _cache_get(self, key: str) -> ModelResponse | None:
        if not self.settings.models.cache_enabled:
            return None
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
        return hit

    def _cache_put(self, key: str, response: ModelResponse) -> None:
        if not self.settings.models.cache_enabled:
            return
        self._cache[key] = response
        self._cache.move_to_end(key)
        while len(self._cache) > self._cache_limit:
            self._cache.popitem(last=False)

    # -- public API ---------------------------------------------------------
    def complete(
        self,
        request: ModelRequest,
        *,
        role: ModelRole = ModelRole.REASONING,
        model: str | None = None,
    ) -> ModelResponse:
        self._check_budget()
        key = request.cache_key()
        cached = self._cache_get(key)
        if cached is not None:
            hit = ModelResponse(
                text=cached.text,
                provider=cached.provider,
                model=cached.model,
                usage=cached.usage,
                cost_usd=0.0,
                latency_ms=0.0,
                cached=True,
            )
            self._track(hit)
            return hit

        errors: list[str] = []
        for provider_id in self.select_providers(role):
            provider = self.providers[provider_id]
            attempts = 0
            while attempts <= self.settings.models.max_retries:
                attempts += 1
                started = time.perf_counter()
                try:
                    response = provider.complete(request, model=model)
                    response.latency_ms = (time.perf_counter() - started) * 1000
                    if response.cost_usd == 0.0 and provider_id != "mock":
                        price = DEFAULT_PRICE_PER_1K.get(response.model, 0.0)
                        response.cost_usd = round(
                            response.usage.total / 1000 * price, 6
                        )
                    self._cache_put(key, response)
                    self._track(response)
                    return response
                except ProviderError as exc:
                    errors.append(f"{provider_id}: {exc.code}: {exc}")
                    if not exc.retryable:
                        break
                except Exception as exc:  # network/transport failure
                    errors.append(f"{provider_id}: transport: {exc}")
                    break
        raise ProviderError(
            "all model providers failed: " + "; ".join(errors) or "no providers available",
            retryable=False,
            code="providers_exhausted",
        )

    def structured_complete(
        self,
        schema: type[BaseModel],
        prompt: str,
        *,
        system: str | None = None,
        role: ModelRole = ModelRole.REASONING,
    ) -> BaseModel:
        """Ask for JSON and validate against a Pydantic schema (retry once)."""
        messages = []
        if system:
            messages.append(ChatMessage(role="system", content=system))
        messages.append(
            ChatMessage(
                role="user",
                content=prompt
                + "\n\nRespond with JSON only, matching this schema:\n"
                + str(schema.model_json_schema()),
            )
        )
        request = ModelRequest(
            messages=messages,
            temperature=self.settings.models.temperature,
            max_tokens=self.settings.models.max_tokens,
            response_format="json",
        )
        last_error: Exception | None = None
        for _attempt in range(2):
            response = self.complete(request, role=role)
            try:
                return schema.model_validate_json(response.text)
            except ValidationError as exc:
                last_error = exc
                request = ModelRequest(
                    messages=request.messages
                    + [
                        ChatMessage(role="assistant", content=response.text),
                        ChatMessage(
                            role="user",
                            content="The JSON was invalid. Return only valid JSON for the schema.",
                        ),
                    ],
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                    response_format="json",
                )
        raise ProviderError(
            f"structured output validation failed: {last_error}", code="invalid_structured_output"
        )

    def stats(self) -> dict[str, Any]:
        return {
            "mode": self._mode(),
            "tokens_used": self.tokens_used,
            "cost_used_usd": round(self.cost_used, 6),
            "cache_entries": len(self._cache),
            "providers": sorted(self.providers),
        }


def build_default_router(
    settings: Settings, db: Session | None = None, session_id: str | None = None
) -> ModelRouter:
    """Construct a router with mock always available and real providers optional."""
    from model_providers.anthropic import AnthropicProvider
    from model_providers.gemini import GeminiProvider
    from model_providers.mock import MockProvider
    from model_providers.ollama import OllamaProvider
    from model_providers.openai_compat import OpenAICompatibleProvider

    providers: dict[str, ModelProvider] = {"mock": MockProvider()}
    providers["ollama"] = OllamaProvider(settings)
    if settings.openai_api_key:
        providers["openai"] = OpenAICompatibleProvider(settings)
    if settings.anthropic_api_key:
        providers["anthropic"] = AnthropicProvider(settings)
    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings)
    return ModelRouter(settings, providers, db=db, session_id=session_id)
