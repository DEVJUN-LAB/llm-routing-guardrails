"""Thin stdlib adapter wrapping an OpenAI-compatible /v1/chat/completions API.

Uses urllib.request inside asyncio.to_thread so no third-party HTTP client is required.
Handles HTTP 429 + Retry-After headers cleanly as ProviderError for ResilientRouter.
"""

from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from typing import Any

from llm_routing_guardrails import (
    ModelTier,
    ProviderConfig,
    ProviderError,
    ResilientRouter,
    RoutingRequest,
)


class OpenAICompatibleAdapter:
    """Stateless callable bridging ResilientRouter to OpenAI-compatible endpoints."""

    def __init__(self, endpoints: dict[str, tuple[str, str]]) -> None:
        # Map provider.name -> (base_url, api_key)
        self._endpoints = endpoints

    async def __call__(self, provider: ProviderConfig, request: RoutingRequest) -> str:
        base_url, api_key = self._endpoints[provider.name]
        return await asyncio.to_thread(
            self._post_chat,
            base_url,
            api_key,
            provider.model,
            request,
            provider.timeout_sec,
        )

    def _post_chat(
        self,
        base_url: str,
        api_key: str,
        model: str,
        request: RoutingRequest,
        timeout_sec: float,
    ) -> str:
        url = f"{base_url.rstrip('/')}/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": request.prompt}],
        }
        if request.require_json:
            payload["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            retry_after_raw = exc.headers.get("Retry-After") if exc.headers else None
            retry_after = float(retry_after_raw) if retry_after_raw else None
            retryable = exc.code in {408, 429, 500, 502, 503, 504}
            raise ProviderError(
                f"HTTP {exc.code} from upstream",
                status_code=exc.code,
                retryable=retryable,
                retry_after_sec=retry_after,
            ) from exc
        except urllib.error.URLError as exc:
            raise ProviderError(f"Network failure: {exc.reason}", retryable=True) from exc

        choices = body.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        return str(message.get("content") or "")


def build_example_router() -> ResilientRouter:
    """Construct a sample multi-provider router wired from environment variables."""
    providers = [
        ProviderConfig(name="primary", model="gpt-4.1-mini", tier=ModelTier.BALANCED, priority=1),
        ProviderConfig(
            name="backup",
            model="gemini-2.5-flash",
            tier=ModelTier.BALANCED,
            priority=2,
        ),
    ]
    adapter = OpenAICompatibleAdapter(
        {
            "primary": (
                os.environ.get("PRIMARY_BASE_URL", "https://api.openai.com/v1"),
                os.environ.get("PRIMARY_API_KEY", ""),
            ),
            "backup": (
                os.environ.get(
                    "BACKUP_BASE_URL",
                    "https://generativelanguage.googleapis.com/v1beta/openai",
                ),
                os.environ.get("BACKUP_API_KEY", ""),
            ),
        }
    )
    return ResilientRouter(
        providers,
        adapter,
        failure_threshold=3,
        recovery_timeout_sec=30.0,
        backoff_base_sec=0.25,
    )
