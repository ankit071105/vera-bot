"""LLM providers.

Default target is Groq llama-3.3-70b-versatile (set GROQ_API_KEY). The provider is
swappable via env (LLM_PROVIDER=groq|anthropic|openai|mock) so you can flip to a
frontier model for the final run without touching the pipeline.

A deterministic `mock` provider is used automatically when no key is present so the
server still boots, the endpoints still work, and submission.jsonl can be generated
offline. The mock is template-based — it is NOT meant to score well, only to keep the
pipeline runnable without network/keys.

All real providers run at temperature 0 for determinism (challenge requirement).
"""
from __future__ import annotations
import json
import os
import re
import time
from abc import ABC, abstractmethod
from urllib import request as urlrequest
from urllib.error import HTTPError

TIMEOUT = 25

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) vera-bot/1.0"


def _post_json(url: str, payload: dict, headers: dict, timeout: int = TIMEOUT) -> dict:
    body = json.dumps(payload).encode("utf-8")

    h = {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    h.update(headers)

    req = urlrequest.Request(url, data=body, headers=h)

    MAX_RETRIES = 8

    for attempt in range(MAX_RETRIES):
        try:
            resp = urlrequest.urlopen(req, timeout=timeout)
            return json.loads(resp.read().decode("utf-8"))

        except HTTPError as e:
            error_body = e.read().decode("utf-8")

            if e.code == 429:
                wait = min(2 ** attempt, 60)
                print(f"[429] Rate limited. Waiting {wait}s...")
                time.sleep(wait)
                continue

            print(f"HTTP {e.code}")
            print(error_body)
            raise

        except Exception as e:
            wait = min(2 ** attempt, 30)
            print(f"Retrying after error: {e}")
            time.sleep(wait)

    raise RuntimeError("Maximum retries exceeded")

class LLMProvider(ABC):
    @abstractmethod
    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str: ...

    @property
    @abstractmethod
    def model_name(self) -> str: ...


class GroqProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = ""):
        self.api_key = api_key
        self.model = model or "llama-3.1-8b-instant"

    @property
    def model_name(self) -> str:
        return f"groq/{self.model}"

    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str:
        data = _post_json(
            "https://api.groq.com/openai/v1/chat/completions",
            {"model": self.model,
             "messages": [{"role": "system", "content": system},
                          {"role": "user", "content": prompt}],
             "temperature": 0, "max_tokens": max_tokens},
            {"Authorization": f"Bearer {self.api_key}"},
        )
        return data["choices"][0]["message"]["content"]


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = ""):
        self.api_key = api_key
        self.model = model or "claude-sonnet-4-6"

    @property
    def model_name(self) -> str:
        return f"anthropic/{self.model}"

    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str:
        data = _post_json(
            "https://api.anthropic.com/v1/messages",
            {"model": self.model, "max_tokens": max_tokens, "temperature": 0,
             "system": system, "messages": [{"role": "user", "content": prompt}]},
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
        )
        return data["content"][0]["text"]


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, model: str = ""):
        self.api_key = api_key
        self.model = model or "gpt-4o"

    @property
    def model_name(self) -> str:
        return f"openai/{self.model}"

    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str:
        data = _post_json(
            "https://api.openai.com/v1/chat/completions",
            {"model": self.model,
             "messages": [{"role": "system", "content": system},
                          {"role": "user", "content": prompt}],
             "temperature": 0, "max_tokens": max_tokens},
            {"Authorization": f"Bearer {self.api_key}"},
        )
        return data["choices"][0]["message"]["content"]


class MockProvider(LLMProvider):
    """Deterministic, offline. Reads the JSON spec the pipeline hands it and fills a
    template. Keeps the bot runnable with no key; not tuned to score well."""

    @property
    def model_name(self) -> str:
        return "mock/deterministic"

    def complete(self, system: str, prompt: str, max_tokens: int = 600) -> str:
        spec = {}
        m = re.search(r"<SPEC>(.*?)</SPEC>", prompt, re.S)
        if m:
            try:
                spec = json.loads(m.group(1))
            except Exception:
                spec = {}
        name = spec.get("salutation") or spec.get("merchant_name") or "there"
        anchor = spec.get("anchor", "")
        why_now = spec.get("why_now", "")
        offer = spec.get("offer", "")
        ask = spec.get("ask", "Want me to take this forward? Reply YES.")
        parts = [f"Hi {name},"]
        if why_now:
            parts.append(why_now)
        if anchor:
            parts.append(anchor)
        if offer:
            parts.append(offer)
        parts.append(ask)
        return " ".join(p.strip() for p in parts if p.strip())


def build_provider() -> LLMProvider:
    provider = os.environ.get("LLM_PROVIDER", "").lower().strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if provider == "mock":
        return MockProvider()
    if provider == "anthropic" and anthropic_key:
        return AnthropicProvider(anthropic_key, model)
    if provider == "openai" and openai_key:
        return OpenAIProvider(openai_key, model)
    if provider == "groq" and groq_key:
        return GroqProvider(groq_key, model)

    # Auto-detect when LLM_PROVIDER is unset: prefer Groq (the stated target).
    if not provider:
        if groq_key:
            return GroqProvider(groq_key, model)
        if anthropic_key:
            return AnthropicProvider(anthropic_key, model)
        if openai_key:
            return OpenAIProvider(openai_key, model)

    return MockProvider()
