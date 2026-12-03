"""Provider request policies and structured model contracts for the QA engine."""

import json
import re
from email.utils import parsedate_to_datetime
from random import uniform
from time import monotonic, sleep, time
from typing import Protocol

DEFAULT_MODEL = "gpt-5.4-mini-2026-03-17"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TRANSIENT_RETRIES = 3
MODEL_SETTINGS = {
    "deadline_seconds": 300,
    "request_timeout_seconds": 30,
    "transient_retries": 1,
    "max_output_tokens": 1536,
}
OPENAI_SETTINGS = {"reasoning_effort": "none", "store": False}


class EngineError(RuntimeError):
    code = "engine_error"


class EngineNotReady(EngineError):
    code = "model_not_ready"


class EngineProviderError(EngineError):
    code = "provider_error"


class EngineDeadlineError(EngineProviderError):
    code = "run_deadline"


class EngineReplayError(EngineError):
    code = "unsupported_replay"


class InvalidModelOutput(ValueError):
    pass


class ModelTransport(Protocol):
    def complete(self, *, model: str, instructions: str, input_text: str, schema: dict, name: str) -> dict: ...


def is_gemini_model_id(model: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", model))


def _request_timeout(settings, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise EngineDeadlineError("The run reached its time limit.")
    return min(remaining, settings["request_timeout_seconds"])


def _retryable_status(status):
    return status in (408, 429) or status >= 500


def _wait_for_retry(deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise EngineDeadlineError("The run reached its time limit.")
    sleep(min(1.0, remaining))


def _retry_after_seconds(value):
    if not value:
        return 0.0
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
        return max(0.0, when.timestamp() - time()) if when.tzinfo else 0.0
    except (ValueError, OverflowError, OSError):
        return 0.0


def _parse_output(text):
    try:
        result = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise InvalidModelOutput("The model did not return readable structured output.") from exc
    if not isinstance(result, dict):
        raise InvalidModelOutput("The model response was incomplete or could not be evaluated.")
    return result


class OpenAITransport:
    def __init__(self, api_key: str, settings: dict, deadline: float):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, base_url="https://api.openai.com/v1", max_retries=0)
        self._settings = settings
        self._deadline = deadline

    def complete(self, *, model, instructions, input_text, schema, name):
        from openai import APIConnectionError, APIError, APIStatusError

        for attempt in range(self._settings["transient_retries"] + 1):
            timeout = _request_timeout(self._settings, self._deadline)
            try:
                response = self._client.responses.create(
                    model=model,
                    instructions=instructions,
                    input=input_text,
                    text={"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}},
                    reasoning={"effort": self._settings["reasoning_effort"]},
                    max_output_tokens=self._settings["max_output_tokens"],
                    store=self._settings["store"],
                    timeout=timeout,
                )
                break
            except APIError as exc:
                retryable = isinstance(exc, APIConnectionError) or (
                    isinstance(exc, APIStatusError) and _retryable_status(exc.status_code)
                )
                if not retryable or attempt == self._settings["transient_retries"]:
                    detail = f" (HTTP {exc.status_code})" if isinstance(exc, APIStatusError) else ""
                    raise EngineProviderError(f"Could not get a response from OpenAI{detail}.") from exc
                _wait_for_retry(self._deadline)
        _request_timeout(self._settings, self._deadline)
        if response.status != "completed":
            raise InvalidModelOutput("The model response was incomplete or could not be evaluated.")
        return _parse_output(response.output_text)

    def close(self):
        self._client.close()


class GeminiTransport:
    def __init__(
        self, api_key: str, settings: dict, deadline: float, expected_model_version: str | None = None,
        *, on_retry=None,
    ):
        import httpx

        self._client = httpx.Client(
            base_url="https://generativelanguage.googleapis.com/v1beta/",
            headers={"x-goog-api-key": api_key},
            follow_redirects=False,
        )
        self._settings = settings
        self._deadline = deadline
        self._on_retry = on_retry
        self.model_version = expected_model_version

    def _retry(self, operation, attempt, status=None, retry_after=None):
        delay = max(2 ** (attempt + 1), _retry_after_seconds(retry_after)) + uniform(0, 0.5)
        if delay >= self._deadline - monotonic():
            raise EngineDeadlineError("The run has too little time left to retry Gemini.")
        if self._on_retry is not None:
            self._on_retry(operation, status, attempt + 1, self._settings["transient_retries"], delay)
        sleep(delay)

    def complete(self, *, model, instructions, input_text, schema, name):
        import httpx

        if not is_gemini_model_id(model):
            raise EngineProviderError("The Gemini model name is invalid.")
        generation_config = {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
            "maxOutputTokens": self._settings["max_output_tokens"],
        }
        if self._settings["thinking_level"] is not None:
            generation_config["thinkingConfig"] = {"thinkingLevel": self._settings["thinking_level"]}
        body = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": input_text}]}],
            "generationConfig": generation_config,
        }
        retries = self._settings["transient_retries"]
        for attempt in range(retries + 1):
            timeout = _request_timeout(self._settings, self._deadline)
            try:
                response = self._client.post(f"models/{model}:generateContent", json=body, timeout=timeout)
                response.raise_for_status()
                break
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if not _retryable_status(status) or attempt == retries:
                    if status in (400, 401, 403, 404):
                        raise EngineProviderError("Gemini rejected the request. Check the API key and model name.") from exc
                    if status == 429:
                        raise EngineProviderError("Gemini requests reached the project's limit.") from exc
                    raise EngineProviderError(f"Could not get a response from Gemini (HTTP {status}).") from exc
                self._retry(name, attempt, status, exc.response.headers.get("Retry-After"))
            except httpx.TransportError as exc:
                if attempt == retries:
                    raise EngineProviderError("Could not connect to Gemini.") from exc
                self._retry(name, attempt)
        _request_timeout(self._settings, self._deadline)

        try:
            payload = response.json()
            actual_model_version = payload.get("modelVersion")
            candidate = payload["candidates"][0]
            if candidate.get("finishReason") == "MAX_TOKENS":
                raise InvalidModelOutput("The Gemini response exceeded the output limit.")
            if candidate["finishReason"] != "STOP":
                raise ValueError
            text = "".join(part["text"] for part in candidate["content"]["parts"] if "text" in part and not part.get("thought"))
        except InvalidModelOutput:
            raise
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            raise InvalidModelOutput("The Gemini response was incomplete or could not be evaluated.") from exc

        if self.model_version is not None and actual_model_version != self.model_version:
            raise EngineReplayError("The Gemini model version changed. Start a new reference run to compare results.")
        if isinstance(actual_model_version, str) and actual_model_version:
            self.model_version = actual_model_version
        return _parse_output(text)

    def close(self):
        self._client.close()


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


TEXT = {"type": "string"}
INTEGER = {"type": "integer"}
ACTION = {"type": "string", "enum": ["answer", "redirect"]}
CRITERION = object_schema(points=INTEGER, justification=TEXT, answer_ref={"type": "string", "enum": ["candidate-answer"]})
CRITERIA = object_schema(accuracy=CRITERION, completeness=CRITERION, evidence=CRITERION, clarity=CRITERION)


def adaptive_assessment_schema(excerpt_count: int) -> dict:
    excerpt_id = {"type": "integer", "minimum": 1, "maximum": excerpt_count}
    evidence = nullable(object_schema(first=excerpt_id, last=excerpt_id))
    criterion = object_schema(
        level={"type": "string", "enum": ["missing", "partial", "meets", "full"]},
        evidence=evidence, justification=TEXT,
    )
    concept = object_schema(
        id=TEXT, status={"type": "string", "enum": ["covered", "missing", "contradicted"]}, evidence=evidence,
    )
    return object_schema(
        feedback=TEXT,
        criteria=object_schema(accuracy=criterion, completeness=criterion, reasoning=criterion, clarity=criterion),
        concepts={"type": "array", "items": concept},
    )

SCHEMAS = {
    "candidate_reply": object_schema(answer=TEXT, has_example={"type": "boolean"}),
    "interview_turn": object_schema(reply=TEXT, score=nullable(INTEGER), action=ACTION),
    "interview_rubric_turn": object_schema(reply=TEXT, criteria=nullable(CRITERIA), action=ACTION),
    "review_proposal": object_schema(title=TEXT, detail=TEXT, evidence_seq={"type": "array", "items": INTEGER}),
    "report_summary": object_schema(summary=TEXT),
}
