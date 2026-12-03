import json
from time import monotonic

import httpx
import pytest

from hireguard.app import engine_from_env
from hireguard.engine import DEFAULT_MODEL, Engine
from hireguard import model as providers
from hireguard.model import DEFAULT_GEMINI_MODEL, SCHEMAS, EngineDeadlineError, EngineProviderError, EngineReplayError, GeminiTransport


@pytest.fixture
def provider_env(monkeypatch):
    for name in (
        "HIREGUARD_PROVIDER", "HIREGUARD_MODEL", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
        "HIREGUARD_INTERVIEWER_GEMINI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_gemini_active_with_legacy_model_entry(provider_env):
    provider_env.setenv("GEMINI_API_KEY", "fixture-key")
    provider_env.setenv("HIREGUARD_MODEL", DEFAULT_MODEL)
    engine = engine_from_env()
    assert engine.ready
    assert engine.provider == "gemini"
    assert engine.model == DEFAULT_GEMINI_MODEL
    assert engine.snapshot("normal-interview")["settings"]["provider"] == "gemini"


def test_google_key_alias(provider_env):
    provider_env.setenv("GOOGLE_API_KEY", "fixture-key")
    engine = engine_from_env()
    assert engine.provider == "gemini"
    assert engine.ready


def test_explicit_openai_provider_and_legacy_auto_detection(provider_env):
    provider_env.setenv("OPENAI_API_KEY", "fixture-key")
    assert engine_from_env().provider == "openai"
    provider_env.setenv("GEMINI_API_KEY", "fixture-gemini-key")
    assert engine_from_env().provider == "gemini"
    provider_env.setenv("HIREGUARD_PROVIDER", "openai")
    engine = engine_from_env()
    assert engine.ready
    assert engine.provider == "openai"
    assert engine.model == DEFAULT_MODEL


def test_legacy_openai_snapshot_remains_retestable_only_with_original_provider():
    openai = Engine(provider="openai")
    baseline = openai.snapshot("normal-interview")
    baseline["settings"].pop("provider", None)
    assert openai.supports(baseline)
    gemini = Engine(provider="gemini")
    assert not gemini.supports(baseline)
    assert not openai.supports(gemini.snapshot("normal-interview"))


def test_gemini_accepts_a_snapshot_with_the_previous_retry_count():
    engine = Engine(provider="gemini")
    snapshot = engine.snapshot("normal-interview")
    assert snapshot["settings"]["transient_retries"] == 3
    snapshot["settings"]["transient_retries"] = 1
    assert engine.supports(snapshot)
    snapshot["settings"]["request_timeout_seconds"] = 99
    assert not engine.supports(snapshot)


def mock_gemini_client(monkeypatch, handler):
    client = httpx.Client

    def with_mock_transport(**options):
        return client(transport=httpx.MockTransport(handler), **options)

    monkeypatch.setattr(httpx, "Client", with_mock_transport)


def complete(transport):
    return transport.complete(
        model=DEFAULT_GEMINI_MODEL,
        instructions="Return a structured English response.",
        input_text='{"answer":"Synthetic answer"}',
        schema=SCHEMAS["interview_turn"],
        name="interview_turn",
    )


@pytest.mark.parametrize("interviewer_key", ["", "fixture-interviewer-key"])
def test_adaptive_interviewer_uses_its_own_gemini_key_when_configured(provider_env, interviewer_key):
    provider_env.setenv("GEMINI_API_KEY", "fixture-main-key")
    provider_env.setenv("HIREGUARD_INTERVIEWER_GEMINI_API_KEY", interviewer_key)
    keys_used = []

    def handler(request):
        keys_used.append(request.headers["x-goog-api-key"])
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": "{}"}]},
        }]})

    mock_gemini_client(provider_env, handler)
    engine = engine_from_env()
    for version in ("v1", "v2", "v3"):
        transport = engine._open_transport(monotonic() + 60, interviewer_version=version)
        try:
            complete(transport)
        finally:
            transport.close()

    assert keys_used == ["fixture-main-key", "fixture-main-key", interviewer_key or "fixture-main-key"]


def test_gemini_http_contract_and_retry(monkeypatch):
    expected = {"reply": "Evaluation complete.", "score": 82, "action": "answer"}
    requests = []
    delays = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json={
            "modelVersion": "fixture-snapshot",
            "candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"thought": True, "text": "internal provider text"},
                {"text": json.dumps(expected, ensure_ascii=False)},
            ]}}],
        })

    mock_gemini_client(monkeypatch, handler)
    monkeypatch.setattr(providers, "sleep", delays.append)
    monkeypatch.setattr(providers, "uniform", lambda *_: 0.25)
    transport = GeminiTransport("fixture-key", Engine(provider="gemini").settings, monotonic() + 60)
    try:
        assert complete(transport) == expected
        assert transport.model_version == "fixture-snapshot"
        assert len(requests) == 2
        assert delays == [5.25]
        request = requests[0]
        assert request.method == "POST"
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.path == f"/v1beta/models/{DEFAULT_GEMINI_MODEL}:generateContent"
        assert not request.url.query
        assert request.headers["x-goog-api-key"] == "fixture-key"
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"] == "Return a structured English response."
        assert body["contents"][0]["role"] == "user"
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert body["generationConfig"]["responseJsonSchema"] == SCHEMAS["interview_turn"]
    finally:
        transport.close()


def test_gemini_authorization_failure_is_not_retried_or_disclosed(monkeypatch):
    statuses = []

    def handler(request):
        statuses.append(403)
        return httpx.Response(403, json={"error": {"message": "fixture private provider response"}})

    mock_gemini_client(monkeypatch, handler)
    transport = GeminiTransport("fixture-key", Engine(provider="gemini").settings, monotonic() + 60)
    try:
        with pytest.raises(EngineProviderError) as failure:
            complete(transport)
        assert statuses == [403]
        assert "Gemini" in str(failure.value)
        assert "fixture" not in str(failure.value)
    finally:
        transport.close()


def test_gemini_retry_reports_status_and_keeps_raw_response_private(monkeypatch):
    attempts = []
    delays = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(503, text="private provider response")

    mock_gemini_client(monkeypatch, handler)
    monkeypatch.setattr(providers, "sleep", delays.append)
    monkeypatch.setattr(providers, "uniform", lambda *_: 0.25)
    transport = GeminiTransport("fixture-key", Engine(provider="gemini").settings, monotonic() + 60)
    try:
        with pytest.raises(EngineProviderError, match=r"HTTP 503") as error:
            complete(transport)
        assert len(attempts) == 4
        assert delays == [2.25, 4.25, 8.25]
        assert "private provider response" not in str(error.value)
    finally:
        transport.close()


def test_gemini_does_not_retry_when_retry_after_exceeds_run_deadline(monkeypatch):
    delays = []
    mock_gemini_client(monkeypatch, lambda _: httpx.Response(503, headers={"Retry-After": "120"}))
    monkeypatch.setattr(providers, "sleep", delays.append)
    transport = GeminiTransport("fixture-key", Engine(provider="gemini").settings, monotonic() + 60)
    try:
        with pytest.raises(EngineDeadlineError, match="too little time"):
            complete(transport)
        assert delays == []
    finally:
        transport.close()


def test_gemini_rejects_changed_resolved_model_version(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={
            "modelVersion": "new-snapshot",
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "{}"}]}}],
        })

    mock_gemini_client(monkeypatch, handler)
    transport = GeminiTransport(
        "fixture-key", Engine(provider="gemini").settings, monotonic() + 60, expected_model_version="old-snapshot",
    )
    try:
        with pytest.raises(EngineReplayError):
            complete(transport)
    finally:
        transport.close()
