"""Interactive provider options separate from the frozen evaluator transport."""

from urllib.parse import urlsplit

import httpx

from backend.model import ModelError, ModelRouter, TransientModelError


class InteractiveRouter(ModelRouter):
    def complete(self, client, provider, messages, tools, tokens, *, timeout=None):
        host = urlsplit(provider.base_url).hostname
        if host != "open.bigmodel.cn" or not provider.name.lower().startswith("glm-5.3"):
            return super().complete(client, provider, messages, tools, tokens, timeout=timeout)

        body = {"model": provider.name, "messages": messages, "max_tokens": max(tokens, 1800),
                "thinking": {"type": "enabled"}, "reasoning_effort": "low"}
        if tools:
            body["tools"] = tools
        else:
            body["response_format"] = {"type": "json_object"}
        deadline = self.settings.timeout if timeout is None else min(self.settings.timeout, timeout)
        try:
            response = client.post(provider.base_url.rstrip("/") + "/chat/completions", json=body,
                                   headers={"Authorization": f"Bearer {provider.api_key}"}, timeout=deadline)
        except httpx.TimeoutException as exc:
            raise TransientModelError(f"{provider.name} request timed out ({type(exc).__name__})") from exc
        except httpx.TransportError as exc:
            raise TransientModelError(f"{provider.name} network connection failed ({type(exc).__name__})") from exc

        if not response.is_success:
            error_type = TransientModelError if response.status_code in {408, 429, 502, 503, 504} else ModelError
            raise error_type(f"{provider.name} returned HTTP {response.status_code}")
        try:
            payload = response.json()
            choice = payload["choices"][0]
            message = choice["message"]
            if not isinstance(message, dict):
                raise TypeError
            usage = payload.get("usage") or {}
            measured = {key: int(usage[key]) for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if usage.get(key) is not None}
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelError(f"{provider.name} returned an invalid response") from exc
        if not (message.get("content") or message.get("tool_calls")):
            detail = " reached its output limit" if choice.get("finish_reason") == "length" else " returned an empty answer"
            raise ModelError(provider.name + detail)
        return message, measured
