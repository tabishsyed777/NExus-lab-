"""Model providers and the model router (no network access)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from configs.settings import ModelSettings, Settings
from model_providers.anthropic import AnthropicProvider
from model_providers.base import (
    BudgetExceededError,
    ChatMessage,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ProviderError,
    TokenUsage,
    estimate_tokens,
)
from model_providers.gemini import GeminiProvider
from model_providers.mock import MockProvider
from model_providers.ollama import OllamaProvider
from model_providers.openai_compat import OpenAICompatibleProvider
from model_providers.router import ModelRouter, build_default_router


def _request(text: str = "Summarize reinforcement learning", fmt: str = "text") -> ModelRequest:
    return ModelRequest(
        messages=[ChatMessage(role="user", content=text)],
        response_format=fmt,
    )


# ---------------------------------------------------------------------------
# base types
# ---------------------------------------------------------------------------
def test_estimate_tokens_and_usage():
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 400) == 100
    usage = TokenUsage(prompt_tokens=3, completion_tokens=4)
    assert usage.total == 7


def test_cache_key_depends_on_content():
    a = _request("hello")
    b = _request("hello")
    c = _request("other")
    assert a.cache_key() == b.cache_key()
    assert a.cache_key() != c.cache_key()
    assert _request("hello", fmt="json").cache_key() != a.cache_key()


# ---------------------------------------------------------------------------
# mock provider
# ---------------------------------------------------------------------------
def test_mock_is_deterministic():
    provider = MockProvider()
    first = provider.complete(_request("same prompt"))
    second = provider.complete(_request("same prompt"))
    assert first.text == second.text
    assert first.provider == "mock"
    assert first.cost_usd == 0.0
    assert first.usage.prompt_tokens > 0
    assert first.usage.completion_tokens > 0
    assert first.raw["synthetic"] is True


def test_mock_json_format_is_valid_json():
    response = MockProvider().complete(_request("give me data", fmt="json"))
    data = json.loads(response.text)
    assert data["provider"] == "mock"
    assert data["synthetic"] is True
    assert 0.0 <= data["confidence"] <= 1.0


def test_mock_capabilities():
    caps = MockProvider().capabilities()
    assert caps.structured_output
    assert caps.local
    assert MockProvider().available()


# ---------------------------------------------------------------------------
# router
# ---------------------------------------------------------------------------
def _router(settings: Settings | None = None, providers: dict | None = None) -> ModelRouter:
    settings = settings or Settings(models=ModelSettings(mode="mock"))
    return ModelRouter(settings, providers or {"mock": MockProvider()})


def test_select_providers_by_mode():
    assert _router().select_providers() == ["mock"]

    local = _router(Settings(models=ModelSettings(mode="local")))
    assert local.select_providers() == ["mock"]  # no ollama provider -> mock fallback

    ollama = OllamaProvider(Settings())
    hybrid = _router(
        Settings(models=ModelSettings(mode="hybrid", fallback_chain=["mock"])),
        {"mock": MockProvider(), "ollama": ollama},
    )
    assert hybrid.select_providers(ModelRole.SUMMARY)[0] == "ollama"
    assert hybrid.select_providers(ModelRole.REASONING) == ["mock"]


def test_cloud_mode_excludes_mock_from_chain():
    settings = Settings(models=ModelSettings(mode="cloud", fallback_chain=["mock", "openai"]))
    router = ModelRouter(settings, {"mock": MockProvider()})
    # openai is not registered -> chain empty -> mock is the last-resort fallback
    assert router.select_providers() == ["mock"]


def test_router_uses_mock_and_caches():
    router = _router()
    first = router.complete(_request("cache me"))
    assert first.cached is False
    second = router.complete(_request("cache me"))
    assert second.cached is True
    assert second.cost_usd == 0.0
    stats = router.stats()
    assert stats["cache_entries"] == 1
    assert stats["mode"] == "mock"
    assert stats["providers"] == ["mock"]


def test_router_cache_can_be_disabled():
    router = _router(Settings(models=ModelSettings(mode="mock", cache_enabled=False)))
    router.complete(_request("no cache"))
    second = router.complete(_request("no cache"))
    assert second.cached is False
    assert router.stats()["cache_entries"] == 0


def test_router_cache_lru_eviction():
    router = _router()
    router._cache_limit = 2
    for prompt in ("a", "b", "c"):
        router.complete(_request(prompt))
    assert len(router._cache) == 2
    # "a" was evicted
    assert router.complete(_request("a")).cached is False


def test_token_budget_enforced():
    router = _router(Settings(models=ModelSettings(mode="mock", token_budget_per_session=1)))
    router.complete(_request("first"))
    with pytest.raises(BudgetExceededError, match="token budget"):
        router.complete(_request("second"))


def test_cost_budget_enforced():
    class Costly(ModelProvider):
        provider_id = "costly"

        def capabilities(self, model=None):
            return MockProvider().capabilities()

        def complete(self, request, model=None):
            return ModelResponse(
                text="costly", provider="costly", model="m",
                usage=TokenUsage(prompt_tokens=1, completion_tokens=1), cost_usd=1.0,
            )

    settings = Settings(
        models=ModelSettings(
            mode="cloud", fallback_chain=["costly"], cost_budget_usd_per_session=0.5
        )
    )
    router = ModelRouter(settings, {"costly": Costly()})
    router.complete(_request("first"))
    with pytest.raises(BudgetExceededError, match="cost budget"):
        router.complete(_request("second"))


def test_router_retries_retryable_errors_then_falls_back():
    class Flaky(ModelProvider):
        provider_id = "flaky"

        def __init__(self):
            self.calls = 0

        def capabilities(self, model=None):
            return MockProvider().capabilities()

        def complete(self, request, model=None):
            self.calls += 1
            raise ProviderError("temporary", retryable=True, code="temporary")

    flaky = Flaky()
    settings = Settings(
        models=ModelSettings(mode="cloud", fallback_chain=["flaky", "backup"], max_retries=1)
    )
    router = ModelRouter(settings, {"flaky": flaky, "backup": MockProvider()})
    response = router.complete(_request("retry"))
    assert response.text
    assert flaky.calls == 2  # initial attempt + 1 retry


def test_router_does_not_retry_non_retryable():
    class Broken(ModelProvider):
        provider_id = "broken"

        def __init__(self):
            self.calls = 0

        def capabilities(self, model=None):
            return MockProvider().capabilities()

        def complete(self, request, model=None):
            self.calls += 1
            raise ProviderError("fatal", retryable=False, code="fatal")

    broken = Broken()
    settings = Settings(models=ModelSettings(mode="cloud", fallback_chain=["broken", "backup"]))
    router = ModelRouter(settings, {"broken": broken, "backup": MockProvider()})
    response = router.complete(_request("x"))
    assert response.text
    assert broken.calls == 1


def test_router_raises_when_all_providers_fail():
    class Broken(ModelProvider):
        provider_id = "broken"

        def capabilities(self, model=None):
            return MockProvider().capabilities()

        def complete(self, request, model=None):
            raise ProviderError("nope", retryable=False, code="nope")

    settings = Settings(models=ModelSettings(mode="cloud", fallback_chain=["broken"]))
    router = ModelRouter(settings, {"broken": Broken()})
    with pytest.raises(ProviderError) as excinfo:
        router.complete(_request("x"))
    assert excinfo.value.code == "providers_exhausted"


def test_structured_complete_success():
    class MockOut(BaseModel):
        summary: str
        confidence: float
        provider: str
        synthetic: bool

    result = _router().structured_complete(MockOut, "give me a summary")
    assert isinstance(result, MockOut)
    assert result.synthetic is True


def test_structured_complete_failure_after_retry():
    class Unrelated(BaseModel):
        answer: str

    with pytest.raises(ProviderError) as excinfo:
        _router().structured_complete(Unrelated, "nope")
    assert excinfo.value.code == "invalid_structured_output"


def test_router_tracks_usage_in_database(db, session_row):
    router = ModelRouter(
        Settings(models=ModelSettings(mode="mock")),
        {"mock": MockProvider()},
        db=db,
        session_id=session_row.id,
    )
    router.complete(_request("db tracked"))
    from database.models import ModelUsage

    rows = db.query(ModelUsage).all()
    assert len(rows) == 1
    assert rows[0].provider == "mock"
    assert rows[0].session_id == session_row.id


def test_build_default_router_provider_set():
    bare = build_default_router(Settings())
    assert {"mock", "ollama"} <= set(bare.providers)
    assert "openai" not in bare.providers

    full = build_default_router(
        Settings(openai_api_key="k", anthropic_api_key="k", gemini_api_key="k")
    )
    assert {"mock", "ollama", "openai", "anthropic", "gemini"} <= set(full.providers)


# ---------------------------------------------------------------------------
# HTTP providers (fake transport)
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, **kwargs):
        self.requests.append({"url": url, **kwargs})
        if self.error is not None:
            raise self.error
        return self.response


def _patch_client(monkeypatch, provider_module, client):
    monkeypatch.setattr(provider_module.httpx, "Client", lambda *a, **k: client)
    return client


def test_openai_provider_parses_response(monkeypatch):
    import model_providers.openai_compat as module

    client = _patch_client(
        monkeypatch, module,
        _FakeClient(_FakeResponse(200, {
            "model": "gpt-test",
            "choices": [{"message": {"content": "hello"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 5},
        })),
    )
    provider = OpenAICompatibleProvider(Settings(openai_api_key="secret"))
    response = provider.complete(_request("hi", fmt="json"))
    assert response.text == "hello"
    assert response.model == "gpt-test"
    assert response.usage.total == 8
    payload = client.requests[0]["json"]
    assert payload["response_format"] == {"type": "json_object"}
    assert client.requests[0]["headers"]["Authorization"] == "Bearer secret"


def test_openai_provider_not_configured():
    provider = OpenAICompatibleProvider(Settings())
    assert provider.available() is False
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request())
    assert excinfo.value.code == "not_configured"


@pytest.mark.parametrize("status,retryable", [(429, True), (500, True), (400, False)])
def test_openai_provider_http_errors(monkeypatch, status, retryable):
    import model_providers.openai_compat as module

    _patch_client(monkeypatch, module, _FakeClient(_FakeResponse(status)))
    provider = OpenAICompatibleProvider(Settings(openai_api_key="secret"))
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request())
    assert excinfo.value.retryable is retryable


def test_openai_provider_transport_error(monkeypatch):
    import model_providers.openai_compat as module

    _patch_client(monkeypatch, module, _FakeClient(error=httpx.ConnectError("down")))
    provider = OpenAICompatibleProvider(Settings(openai_api_key="secret"))
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request())
    assert excinfo.value.code == "transport"
    assert excinfo.value.retryable


def test_anthropic_provider_parses_response(monkeypatch):
    import model_providers.anthropic as module

    client = _patch_client(
        monkeypatch, module,
        _FakeClient(_FakeResponse(200, {
            "model": "claude-test",
            "content": [
                {"type": "text", "text": "part1"},
                {"type": "tool_use", "text": "ignored"},
                {"type": "text", "text": "part2"},
            ],
            "usage": {"input_tokens": 2, "output_tokens": 3},
        })),
    )
    provider = AnthropicProvider(Settings(anthropic_api_key="secret"))
    request = ModelRequest(messages=[
        ChatMessage(role="system", content="be nice"),
        ChatMessage(role="user", content="hi"),
        ChatMessage(role="assistant", content="hello"),
    ])
    response = provider.complete(request)
    assert response.text == "part1part2"
    assert response.usage.total == 5
    payload = client.requests[0]["json"]
    assert payload["system"] == "be nice"
    assert [m["role"] for m in payload["messages"]] == ["user", "assistant"]
    assert client.requests[0]["headers"]["anthropic-version"] == "2023-06-01"


def test_anthropic_provider_not_configured():
    with pytest.raises(ProviderError) as excinfo:
        AnthropicProvider(Settings()).complete(_request())
    assert excinfo.value.code == "not_configured"


def test_gemini_provider_parses_response(monkeypatch):
    import model_providers.gemini as module

    client = _patch_client(
        monkeypatch, module,
        _FakeClient(_FakeResponse(200, {
            "candidates": [{"content": {"parts": [{"text": "g1"}, {"text": "g2"}]}}],
            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 2},
        })),
    )
    provider = GeminiProvider(Settings(gemini_api_key="secret"))
    response = provider.complete(
        ModelRequest(messages=[
            ChatMessage(role="system", content="sys"),
            ChatMessage(role="user", content="hi"),
            ChatMessage(role="assistant", content="prev"),
        ], response_format="json")
    )
    assert response.text == "g1g2"
    assert response.usage.total == 3
    payload = client.requests[0]["json"]
    assert payload["systemInstruction"]["parts"][0]["text"] == "sys"
    assert [c["role"] for c in payload["contents"]] == ["user", "model"]
    assert payload["generationConfig"]["responseMimeType"] == "application/json"
    assert client.requests[0]["params"]["key"] == "secret"


def test_gemini_provider_not_configured():
    with pytest.raises(ProviderError):
        GeminiProvider(Settings()).complete(_request())


def test_ollama_provider_parses_response(monkeypatch):
    import model_providers.ollama as module

    client = _patch_client(
        monkeypatch, module,
        _FakeClient(_FakeResponse(200, {
            "message": {"content": "local answer"},
            "prompt_eval_count": 4,
            "eval_count": 6,
            "done_reason": "stop",
        })),
    )
    provider = OllamaProvider(Settings())
    response = provider.complete(_request("hi", fmt="json"))
    assert response.text == "local answer"
    assert response.usage.total == 10
    assert response.raw["done_reason"] == "stop"
    assert client.requests[0]["json"]["format"] == "json"
