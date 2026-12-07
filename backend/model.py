"""Provider settings and OpenAI-compatible tool-call transport."""

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from .datasets import ROOT


class ModelError(RuntimeError):
    pass


class TransientModelError(ModelError):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    api_key: str = field(repr=False)

    @property
    def configured(self):
        return bool(self.api_key and not self.api_key.startswith("replace_with"))


@dataclass(frozen=True)
class ModelSettings:
    primary: Provider
    fallback: Provider
    max_steps: int = 12
    max_total_tokens: int = 240_000
    timeout: float = 30.0

    @classmethod
    def from_environment(cls, env_path=ROOT / ".env"):
        values = {**dotenv_values(env_path), **os.environ}
        return cls(
            primary=Provider(values.get("PRIMARY_MODEL") or "deepseek-flash",
                             values.get("PRIMARY_BASE_URL") or "https://api.deepseek.com/v1",
                             values.get("PRIMARY_API_KEY") or ""),
            fallback=Provider(values.get("FALLBACK_MODEL") or "glm-5.3-flash",
                              values.get("FALLBACK_BASE_URL") or "https://open.bigmodel.cn/api/paas/v4",
                              values.get("FALLBACK_API_KEY") or ""),
            max_steps=int(values.get("AGENT_MAX_STEPS") or 12),
            max_total_tokens=int(values.get("AGENT_MAX_TOTAL_TOKENS") or 240_000),
            timeout=float(values.get("LLM_TIMEOUT_SEC") or 30),
        )


class ModelRouter:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport

    def providers(self, profile):
        first = (self.settings.primary, self.settings.fallback)
        order = first if profile == "primary" else first[::-1]
        return [provider for provider in order if provider.configured]

    def session(self):
        return httpx.Client(timeout=self.settings.timeout, transport=self.transport)

    def complete(self, client, provider, messages, tools, tokens, *, timeout=None):
        request = {"model": provider.name, "messages": messages, "max_tokens": tokens}
        if tools:
            request["tools"] = tools
        else:
            request["response_format"] = {"type": "json_object"}
        # DeepSeek's documented non-thinking tool mode keeps the interactive round short.
        if urlsplit(provider.base_url).hostname == "api.deepseek.com":
            request["thinking"] = {"type": "disabled"}
        try:
            call_timeout = self.settings.timeout if timeout is None else min(self.settings.timeout, timeout)
            response = client.post(
                provider.base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + provider.api_key},
                json=request, timeout=call_timeout,
            )
            if response.status_code in {408, 429, 502, 503, 504}:
                raise TransientModelError(f"{provider.name} returned HTTP {response.status_code}")
            if not response.is_success:
                raise ModelError(f"{provider.name} returned HTTP {response.status_code}")
            payload = response.json()
            message = payload["choices"][0]["message"]
            if not isinstance(message, dict):
                raise TypeError
            usage = payload.get("usage") or {}
            measured = {key: int(usage[key]) for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if usage.get(key) is not None}
            return message, measured
        except httpx.TimeoutException as exc:
            raise TransientModelError(f"{provider.name} request timed out ({type(exc).__name__})") from exc
        except httpx.TransportError as exc:
            raise TransientModelError(f"{provider.name} network connection failed ({type(exc).__name__})") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelError(f"{provider.name} returned an invalid response") from exc
