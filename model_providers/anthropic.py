"""Anthropic Messages API provider."""

from __future__ import annotations

import httpx

from configs import Settings
from model_providers.base import (
    ModelCapabilities,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderError,
    TokenUsage,
)


class AnthropicProvider(ModelProvider):
    provider_id = "anthropic"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def available(self) -> bool:
        return bool(self.settings.anthropic_api_key)

    def capabilities(self, model: str | None = None) -> ModelCapabilities:
        return ModelCapabilities(
            structured_output=True, streaming=True, max_context_tokens=200000
        )

    def complete(self, request: ModelRequest, model: str | None = None) -> ModelResponse:
        if not self.settings.anthropic_api_key:
            raise ProviderError("ANTHROPIC key not configured", code="not_configured")
        model_name = model or self.settings.models.anthropic_model
        system = "\n".join(m.content for m in request.messages if m.role == "system")
        messages = [
            {"role": m.role, "content": m.content}
            for m in request.messages
            if m.role in ("user", "assistant")
        ]
        payload: dict = {
            "model": model_name,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if system:
            payload["system"] = system
        try:
            with httpx.Client(timeout=self.settings.models.timeout_seconds) as client:
                resp = client.post(
                    f"{self.settings.models.anthropic_base_url.rstrip('/')}/v1/messages",
                    headers={
                        "x-api-key": self.settings.anthropic_api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"anthropic unreachable: {exc}", retryable=True, code="transport"
            ) from exc
        if resp.status_code != 200:
            retryable = resp.status_code == 429 or resp.status_code >= 500
            raise ProviderError(
                f"anthropic HTTP {resp.status_code}", retryable=retryable, code="http_error"
            )
        data = resp.json()
        text = "".join(
            block.get("text", "")
            for block in data.get("content", [])
            if block.get("type") == "text"
        )
        usage = data.get("usage") or {}
        return ModelResponse(
            text=text,
            provider=self.provider_id,
            model=data.get("model", model_name),
            usage=TokenUsage(
                prompt_tokens=int(usage.get("input_tokens", 0)),
                completion_tokens=int(usage.get("output_tokens", 0)),
            ),
        )
