"""Interchangeable AI provider adapters.

Each adapter speaks the provider's public REST API through httpx, so no vendor SDK is required.
Keys are taken from environment variables first, then from the encrypted `ai_keys` system setting.
If no provider is configured the application uses the template engine (services/ai/templates.py).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import logger
from app.core.security import decrypt_secret
from app.models import AIRequestLog
from app.services.settings_service import get_setting

PROVIDERS = ("openai", "anthropic", "gemini")


class AIProviderError(RuntimeError):
    pass


@dataclass
class ProviderConfig:
    name: str
    api_key: str
    model: str
    temperature: float = 0.4
    timeout: int = 60


class BaseProvider:
    name = "base"

    def __init__(self, cfg: ProviderConfig, client: httpx.Client | None = None) -> None:
        self.cfg = cfg
        self.client = client or httpx.Client(timeout=cfg.timeout)

    def complete(self, system: str, prompt: str, json_mode: bool = False, max_tokens: int = 4000) -> str:
        raise NotImplementedError

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self.client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise AIProviderError(f"{self.name}: network error: {exc}") from exc
        if resp.status_code >= 400:
            snippet = resp.text[:300]
            raise AIProviderError(f"{self.name}: HTTP {resp.status_code}: {snippet}")
        try:
            return resp.json()
        except ValueError as exc:
            raise AIProviderError(f"{self.name}: invalid JSON response") from exc


class OpenAIProvider(BaseProvider):
    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"

    def complete(self, system: str, prompt: str, json_mode: bool = False, max_tokens: int = 4000) -> str:
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": self.cfg.temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = self._post(self.url, {"Authorization": f"Bearer {self.cfg.api_key}"}, body)
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("openai: unexpected response shape") from exc


class AnthropicProvider(BaseProvider):
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def complete(self, system: str, prompt: str, json_mode: bool = False, max_tokens: int = 4000) -> str:
        if json_mode:
            prompt += "\n\nRespond with a single valid JSON object and nothing else."
        body = {
            "model": self.cfg.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {"x-api-key": self.cfg.api_key, "anthropic-version": "2023-06-01"}
        data = self._post(self.url, headers, body)
        try:
            return "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")
        except (KeyError, TypeError) as exc:
            raise AIProviderError("anthropic: unexpected response shape") from exc


class GeminiProvider(BaseProvider):
    name = "gemini"

    def complete(self, system: str, prompt: str, json_mode: bool = False, max_tokens: int = 4000) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.cfg.model}:generateContent"
        gen_cfg: dict[str, Any] = {"temperature": self.cfg.temperature, "maxOutputTokens": max_tokens}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        data = self._post(url, {"x-goog-api-key": self.cfg.api_key}, body)
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("gemini: unexpected response shape") from exc


_CLASSES: dict[str, type[BaseProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
}


def _env_key(name: str) -> str | None:
    return {"openai": settings.openai_api_key, "anthropic": settings.anthropic_api_key,
            "gemini": settings.gemini_api_key}.get(name)


def resolve_key(db: Session, name: str) -> tuple[str | None, str]:
    """Return (key, source) where source is 'environment', 'database' or 'none'."""
    env = _env_key(name)
    if env:
        return env, "environment"
    stored = get_setting(db, "ai_keys").get(name)
    if stored:
        key = decrypt_secret(stored)
        if key:
            return key, "database"
    return None, "none"


def configured_provider_name(db: Session) -> str:
    cfg = get_setting(db, "ai")
    name = cfg.get("provider") or settings.ai_provider
    return name if name in PROVIDERS else "template"


def get_provider(db: Session, name: str | None = None, client: httpx.Client | None = None) -> BaseProvider | None:
    """Return the active provider, or None when the template engine should be used."""
    name = name or configured_provider_name(db)
    if name not in _CLASSES:
        return None
    key, _ = resolve_key(db, name)
    if not key:
        return None
    cfg = get_setting(db, "ai")
    model = cfg.get(f"{name}_model") or getattr(settings, f"{name}_model")
    return _CLASSES[name](
        ProviderConfig(name=name, api_key=key, model=model, temperature=float(cfg.get("temperature", 0.4)),
                       timeout=settings.ai_timeout_seconds),
        client=client,
    )


def log_request(db: Session, user_id: int | None, provider: str, purpose: str, status: str,
                started: float, error: str | None = None) -> None:
    db.add(AIRequestLog(user_id=user_id, provider=provider, purpose=purpose, status=status,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        error_message=(error or "")[:500] or None))
    if error:
        logger.warning("ai provider error", extra={"provider": provider, "purpose": purpose, "error": error[:300]})


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_json(text: str) -> Any:
    """Extract the first JSON object/array from a model response."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        return json.loads(cleaned)
    except ValueError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start, end = cleaned.find(open_c), cleaned.rfind(close_c)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except ValueError:
                continue
    raise AIProviderError("Model response did not contain valid JSON.")
