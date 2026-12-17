"""Google Gemini generateContent provider."""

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


class GeminiProvider(ModelProvider):
    provider_id = "gemini"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def available(self) -> bool:
        return bool(self.settings.gemini_api_key)

    def capabilities(self, model: str | None = None) -> ModelCapabilities:
        return ModelCapabilities(
            structured_output=True, streaming=True, max_context_tokens=1000000
        )

    def complete(self, request: ModelRequest, model: str | None = None) -> ModelResponse:
        if not self.settings.gemini_api_key:
            raise ProviderError("GEMINI key not configured", code="not_configured")
        model_name = model or self.settings.models.gemini_model
        system = "\n".join(m.content for m in request.messages if m.role == "system")
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]
        payload: dict = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if request.response_format == "json":
            payload["generationConfig"]["responseMimeType"] = "application/json"
        try:
            with httpx.Client(timeout=self.settings.models.timeout_seconds) as client:
                resp = client.post(
                    f"{self.settings.models.gemini_base_url.rstrip('/')}/v1beta/models/"
                    f"{model_name}:generateContent",
                    params={"key": self.settings.gemini_api_key},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"gemini unreachable: {exc}", retryable=True, code="transport"
            ) from exc
        if resp.status_code != 200:
            retryable = resp.status_code == 429 or resp.status_code >= 500
            raise ProviderError(
                f"gemini HTTP {resp.status_code}", retryable=retryable, code="http_error"
            )
        data = resp.json()
        candidates = data.get("candidates") or [{}]
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata") or {}
        return ModelResponse(
            text=text,
            provider=self.provider_id,
            model=model_name,
            usage=TokenUsage(
                prompt_tokens=int(usage.get("promptTokenCount", 0)),
                completion_tokens=int(usage.get("candidatesTokenCount", 0)),
            ),
        )
