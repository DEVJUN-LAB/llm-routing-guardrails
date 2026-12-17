"""Multi-provider tier router with circuit breaking and egress validation failover."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from llm_routing_guardrails.circuit_breaker import CircuitBreaker, CircuitState
from llm_routing_guardrails.egress import (
    scrub_secrets,
    strip_think_blocks,
    validate_json_output,
)
from llm_routing_guardrails.models import (
    AttemptRecord,
    ProviderConfig,
    ProviderError,
    RoutingRequest,
    RoutingResponse,
)


class AsyncProviderCallable(Protocol):
    """Adapter contract invoked by ResilientRouter for each provider attempt."""

    def __call__(self, provider: ProviderConfig, request: RoutingRequest) -> Awaitable[str]: ...


class AllProvidersExhaustedError(RuntimeError):
    """Raised when every candidate provider is open or fails validation/execution."""

    def __init__(self, attempts: tuple[AttemptRecord, ...]) -> None:
        summary = "; ".join(f"{a.provider_name}:{a.reason}" for a in attempts)
        super().__init__(f"All providers exhausted ({summary})")
        self.attempts = attempts


class ResilientRouter:
    """Routes requests across priority-ordered tier providers with failover guards."""

    def __init__(
        self,
        providers: list[ProviderConfig],
        caller: AsyncProviderCallable,
        *,
        failure_threshold: int = 3,
        recovery_timeout_sec: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not providers:
            raise ValueError("At least one ProviderConfig is required")

        self._providers = sorted(providers, key=lambda p: p.priority)
        self._caller = caller
        self._clock = clock
        self._breakers: dict[str, CircuitBreaker] = {
            p.name: CircuitBreaker(
                failure_threshold=failure_threshold,
                recovery_timeout_sec=recovery_timeout_sec,
                clock=clock,
            )
            for p in self._providers
        }

    def breaker_state(self, provider_name: str) -> CircuitState:
        """Inspect current circuit breaker state for diagnostics or tests."""
        return self._breakers[provider_name].state

    async def route(self, request: RoutingRequest) -> RoutingResponse:
        """Execute request against matching tier providers until one passes egress guards."""
        candidates = [p for p in self._providers if p.tier is request.tier]
        if not candidates:
            raise ValueError(f"No providers registered for tier={request.tier.value}")

        attempts: list[AttemptRecord] = []

        for provider in candidates:
            breaker = self._breakers[provider.name]
            if not breaker.allow_request():
                attempts.append(
                    AttemptRecord(
                        provider_name=provider.name,
                        model=provider.model,
                        succeeded=False,
                        reason="circuit_open",
                        latency_ms=0.0,
                    )
                )
                continue

            started = self._clock()
            try:
                raw_text = await asyncio.wait_for(
                    self._caller(provider, request),
                    timeout=provider.timeout_sec,
                )
            except TimeoutError:
                breaker.record_failure()
                attempts.append(
                    AttemptRecord(
                        provider_name=provider.name,
                        model=provider.model,
                        succeeded=False,
                        reason="provider_timeout",
                        latency_ms=self._elapsed_ms(started),
                    )
                )
                continue
            except ProviderError as exc:
                breaker.record_failure()
                reason = f"http_{exc.status_code}" if exc.status_code else str(exc)
                attempts.append(
                    AttemptRecord(
                        provider_name=provider.name,
                        model=provider.model,
                        succeeded=False,
                        reason=reason,
                        latency_ms=self._elapsed_ms(started),
                    )
                )
                if not exc.retryable:
                    break
                continue

            cleaned = strip_think_blocks(raw_text)
            if request.scrub_output:
                cleaned = scrub_secrets(cleaned)

            parsed_json = None
            if request.require_json:
                validation = validate_json_output(cleaned)
                if not validation.passed:
                    # HTTP 200 empty/truncated JSON indicates silent upstream degradation.
                    breaker.record_failure()
                    attempts.append(
                        AttemptRecord(
                            provider_name=provider.name,
                            model=provider.model,
                            succeeded=False,
                            reason=validation.reason,
                            latency_ms=self._elapsed_ms(started),
                        )
                    )
                    continue
                cleaned = validation.cleaned_text
                parsed_json = validation.payload

            breaker.record_success()
            attempts.append(
                AttemptRecord(
                    provider_name=provider.name,
                    model=provider.model,
                    succeeded=True,
                    reason="ok",
                    latency_ms=self._elapsed_ms(started),
                )
            )
            return RoutingResponse(
                provider_name=provider.name,
                model=provider.model,
                content=cleaned,
                parsed_json=parsed_json,
                attempts=tuple(attempts),
            )

        raise AllProvidersExhaustedError(tuple(attempts))

    def _elapsed_ms(self, started: float) -> float:
        return round(max(0.0, (self._clock() - started) * 1000.0), 2)
