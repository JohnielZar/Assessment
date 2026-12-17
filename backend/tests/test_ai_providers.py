"""AI provider adapters and fallbacks, exercised with a mocked HTTP transport (no network, no real keys)."""
from __future__ import annotations

import json

import httpx
import pytest

from app.services.ai import assistant as assistant_module
from app.services.ai import generator as generator_module
from app.services.ai.providers import (
    AIProviderError,
    AnthropicProvider,
    GeminiProvider,
    OpenAIProvider,
    ProviderConfig,
    parse_json,
)


def _cfg(name: str) -> ProviderConfig:
    return ProviderConfig(name=name, api_key="test-key", model="test-model", temperature=0.2, timeout=5)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_openai_request_and_response_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    out = OpenAIProvider(_cfg("openai"), _client(handler)).complete("sys", "prompt", json_mode=True)
    assert out == '{"ok": true}'
    assert seen["url"].endswith("/v1/chat/completions")
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][0]["role"] == "system"


def test_anthropic_request_and_response_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Hello"}, {"type": "text", "text": "!"}]})

    out = AnthropicProvider(_cfg("anthropic"), _client(handler)).complete("sys", "prompt")
    assert out == "Hello!"
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == "test-key"
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    assert seen["body"]["system"] == "sys" and seen["body"]["max_tokens"] > 0


def test_gemini_request_and_response_shape():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Hi"}]}}]})

    out = GeminiProvider(_cfg("gemini"), _client(handler)).complete("sys", "prompt", json_mode=True)
    assert out == "Hi"
    assert "test-model:generateContent" in seen["url"] and "key=" not in seen["url"]
    assert seen["key"] == "test-key"


@pytest.mark.parametrize("status,body", [(500, {"error": "boom"}), (200, {"unexpected": True})])
def test_provider_errors_are_raised_cleanly(status, body):
    client = _client(lambda r: httpx.Response(status, json=body))
    with pytest.raises(AIProviderError):
        OpenAIProvider(_cfg("openai"), client).complete("s", "p")


def test_parse_json_handles_fences_and_prose():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here you go: {"items": []} hope it helps') == {"items": []}
    with pytest.raises(AIProviderError):
        parse_json("no json here")


GOOD_ITEM = {"spec_index": 0, "stem": "Which planet is closest to the Sun?",
             "options": [{"text": "Mercury", "is_correct": True}, {"text": "Venus"}, {"text": "Earth"}, {"text": "Mars"}],
             "explanation": "Mercury orbits closest to the Sun.", "learning_objective": "Identify planets."}
BAD_ITEM = {"spec_index": 1, "stem": "Broken", "options": [{"text": "only one", "is_correct": True}]}


def test_generator_uses_ai_items_and_falls_back_per_item(world, monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        payload = {"items": [GOOD_ITEM, BAD_ITEM]}
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(payload)}]})

    provider = AnthropicProvider(_cfg("anthropic"), _client(handler))
    monkeypatch.setattr(generator_module, "get_provider", lambda db, name=None: provider)
    t = world.api(world.teacher)
    r = t.post("/ai/generate", json={"title": "Planets quiz", "competency_text": "Describes the solar system.",
                                     "type_counts": {"multiple_choice": 2}, "seed": 1})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert items[0]["source"] == "ai" and items[0]["stem"] == GOOD_ITEM["stem"]
    assert items[1]["source"] == "template"  # invalid AI output is replaced, never passed through
    assert calls, "the provider should have been called"


def test_generator_reports_provider_outage_and_still_returns_items(world, monkeypatch):
    provider = OpenAIProvider(_cfg("openai"), _client(lambda r: httpx.Response(503, text="unavailable")))
    monkeypatch.setattr(generator_module, "get_provider", lambda db, name=None: provider)
    r = world.api(world.teacher).post("/ai/generate", json={"title": "Outage quiz", "competency_text": "Adds fractions.",
                                                             "type_counts": {"true_false": 3}})
    body = r.json()
    assert r.status_code == 200 and len(body["items"]) == 3
    assert any("unavailable" in w for w in body["warnings"])


def test_assistant_never_sends_learner_identities(world, db, monkeypatch):
    from tests.conftest import publish_exam

    exam = publish_exam(world.api(world.teacher), world, question_ids=[world.questions[0].id])
    student = world.api(world.student_users[0].username)
    att = student.post(f"/student/exams/{exam['id']}/start").json()
    student.post(f"/student/attempts/{att['attempt_id']}/submit", json={"answers": []})

    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request.content.decode())
        return httpx.Response(200, json={"choices": [{"message": {"content": "Suggested activities..."}}]})

    provider = OpenAIProvider(_cfg("openai"), _client(handler))
    monkeypatch.setattr(assistant_module, "get_provider", lambda db, name=None: provider)
    t = world.api(world.teacher)
    for task in ("analyze_results", "suggest_interventions"):
        r = t.post("/ai/assistant", json={"task": task, "assessment_id": exam["id"], "class_id": world.cls.id})
        assert r.status_code == 200, r.text
    sent = "\n".join(captured)
    assert captured
    for s in world.students:
        assert s.lrn not in sent
        assert s.first_name not in sent
