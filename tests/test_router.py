"""Tests for ResilientRouter failover, HTTP 200 degradation handling, and circuit breaking."""

import asyncio

import pytest

from llm_routing_guardrails import (
    AllProvidersExhaustedError,
    AttemptRecord,
    CircuitState,
    ModelTier,
    ProviderConfig,
    ProviderError,
    ResilientRouter,
    RoutingRequest,
)


def _providers() -> list[ProviderConfig]:
    return [
        ProviderConfig(name="primary", model="model-p", tier=ModelTier.BALANCED, priority=1),
        ProviderConfig(name="secondary", model="model-s", tier=ModelTier.BALANCED, priority=2),
        ProviderConfig(name="fast-only", model="model-f", tier=ModelTier.FAST, priority=1),
    ]


def test_router_fails_over_on_429_and_scrubs_output() -> None:
    calls: list[str] = []

    async def caller(provider: ProviderConfig, request: RoutingRequest) -> str:
        calls.append(provider.name)
        if provider.name == "primary":
            raise ProviderError("rate limit", status_code=429, retryable=True)
        return "<think>reasoning</think>ok key=sk-abcdefghijklmnopqrstuvwxyz1234"

    router = ResilientRouter(_providers(), caller)
    response = asyncio.run(router.route(RoutingRequest(prompt="hello", tier=ModelTier.BALANCED)))

    assert calls == ["primary", "secondary"]
    assert response.provider_name == "secondary"
    assert response.content == "ok key=[REDACTED_API_KEY]"
    assert len(response.attempts) == 2
    assert response.attempts[0].reason == "http_429"
    assert response.attempts[1].succeeded is True


def test_router_treats_http_200_truncated_json_as_retryable_failure() -> None:
    async def caller(provider: ProviderConfig, request: RoutingRequest) -> str:
        if provider.name == "primary":
            return '{"result": "incomplete'
        return '```json\n{"result": "complete"}\n```'

    router = ResilientRouter(_providers(), caller, failure_threshold=1)
    response = asyncio.run(
        router.route(
            RoutingRequest(prompt="json please", tier=ModelTier.BALANCED, require_json=True)
        )
    )

    assert response.provider_name == "secondary"
    assert response.parsed_json == {"result": "complete"}
    assert router.breaker_state("primary") is CircuitState.OPEN


def test_router_skips_open_breaker_on_subsequent_request() -> None:
    seen: list[str] = []

    async def caller(provider: ProviderConfig, request: RoutingRequest) -> str:
        seen.append(provider.name)
        if provider.name == "primary":
            raise ProviderError("unavailable", status_code=503, retryable=True)
        return "ok"

    router = ResilientRouter(_providers(), caller, failure_threshold=1, recovery_timeout_sec=60.0)
    asyncio.run(router.route(RoutingRequest(prompt="first")))
    seen.clear()
    second = asyncio.run(router.route(RoutingRequest(prompt="second")))

    assert seen == ["secondary"]
    assert second.provider_name == "secondary"
    assert second.attempts[0].reason == "circuit_open"


def test_router_raises_with_attempt_audit_when_all_providers_fail() -> None:
    async def caller(provider: ProviderConfig, request: RoutingRequest) -> str:
        raise ProviderError("down", status_code=503, retryable=True)

    router = ResilientRouter(_providers(), caller)
    with pytest.raises(AllProvidersExhaustedError) as exc_info:
        asyncio.run(router.route(RoutingRequest(prompt="fail")))

    assert len(exc_info.value.attempts) == 2
    assert exc_info.value.attempts[0].provider_name == "primary"
    assert exc_info.value.attempts[1].provider_name == "secondary"


def test_router_honors_retry_after_backoff_on_attempt_hook_and_pii_scrub() -> None:
    sleeps: list[float] = []
    observed: list[AttemptRecord] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def caller(provider: ProviderConfig, request: RoutingRequest) -> str:
        if provider.name == "primary":
            raise ProviderError(
                "rate limited",
                status_code=429,
                retryable=True,
                retry_after_sec=1.5,
            )
        return "reach user@example.com or 010-1111-2222"

    router = ResilientRouter(
        _providers(),
        caller,
        backoff_base_sec=0.5,
        max_backoff_sec=2.0,
        sleep=fake_sleep,
        on_attempt=observed.append,
    )
    res = asyncio.run(router.route(RoutingRequest(prompt="ping", scrub_pii=True)))

    assert sleeps == [1.5]
    assert len(observed) == 2
    assert observed[0].reason == "http_429"
    assert observed[1].succeeded is True
    assert "[REDACTED_EMAIL]" in res.content
    assert "[REDACTED_PHONE]" in res.content
