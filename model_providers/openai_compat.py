"""OpenAI-compatible chat completions provider."""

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


class OpenAICompatibleProvider(ModelProvider):
    provider_id = "openai"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def available(self) -> bool:
        return bool(self.settings.openai_api_key)

    def capabilities(self, model: str | None = None) -> ModelCapabilities:
        return ModelCapabilities(
            structured_output=True, streaming=True, max_context_tokens=128000
        )

    def complete(self, request: ModelRequest, model: str | None = None) -> ModelResponse:
        if not self.settings.openai_api_key:
            raise ProviderError("OPENAI key not configured", code="not_configured")
        model_name = model or self.settings.models.openai_model
        payload: dict = {
            "model": model_name,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_format == "json":
            payload["response_format"] = {"type": "json_object"}
        try:
            with httpx.Client(timeout=self.settings.models.timeout_seconds) as client:
                resp = client.post(
                    f"{self.settings.models.openai_base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise ProviderError(f"openai unreachable: {exc}", retryable=True, code="transport") from exc
        if resp.status_code != 200:
            retryable = resp.status_code == 429 or resp.status_code >= 500
            raise ProviderError(
                f"openai HTTP {resp.status_code}", retryable=retryable, code="http_error"
            )
        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        return ModelResponse(
            text=(choice.get("message") or {}).get("content", ""),
            provider=self.provider_id,
            model=data.get("model", model_name),
            usage=TokenUsage(
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
            ),
        )
