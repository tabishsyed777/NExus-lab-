"""Ollama provider for locally hosted models."""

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


class OllamaProvider(ModelProvider):
    provider_id = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def capabilities(self, model: str | None = None) -> ModelCapabilities:
        return ModelCapabilities(structured_output=True, local=True, max_context_tokens=8192)

    def complete(self, request: ModelRequest, model: str | None = None) -> ModelResponse:
        model_name = model or self.settings.models.ollama_model
        payload = {
            "model": model_name,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
            },
        }
        if request.response_format == "json":
            payload["format"] = "json"
        try:
            with httpx.Client(timeout=self.settings.models.timeout_seconds) as client:
                resp = client.post(
                    f"{self.settings.models.ollama_base_url.rstrip('/')}/api/chat", json=payload
                )
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"ollama unreachable: {exc}", retryable=True, code="transport"
            ) from exc
        if resp.status_code != 200:
            raise ProviderError(
                f"ollama HTTP {resp.status_code}: {resp.text[:300]}",
                retryable=resp.status_code >= 500,
                code="http_error",
            )
        data = resp.json()
        text = (data.get("message") or {}).get("content", "")
        return ModelResponse(
            text=text,
            provider=self.provider_id,
            model=model_name,
            usage=TokenUsage(
                prompt_tokens=int(data.get("prompt_eval_count", 0)),
                completion_tokens=int(data.get("eval_count", 0)),
            ),
            cost_usd=0.0,
            raw={"done_reason": data.get("done_reason")},
        )
