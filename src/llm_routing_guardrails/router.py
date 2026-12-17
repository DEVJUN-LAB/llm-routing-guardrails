"""Multi-provider tier router with circuit breaking, backoff, and egress validation failover."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from llm_routing_guardrails.circuit_breaker import CircuitBreaker, CircuitState
from llm_routing_guardrails.egress import (
    scrub_pii,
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
        backoff_base_sec: float = 0.0,
        max_backoff_sec: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        on_attempt: Callable[[AttemptRecord], None] | None = None,
    ) -> None:
        if not providers:
            raise ValueError("At least one ProviderConfig is required")
        if backoff_base_sec < 0 or max_backoff_sec < 0:
            raise ValueError("Backoff settings must be non-negative")

        self._providers = sorted(providers, key=lambda p: p.priority)
        self._caller = caller
        self._backoff_base_sec = backoff_base_sec
        self._max_backoff_sec = max_backoff_sec
        self._clock = clock
        self._sleep = sleep
        self._on_attempt = on_attempt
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
        failed_calls = 0

        for idx, provider in enumerate(candidates):
            breaker = self._breakers[provider.name]
            if not breaker.allow_request():
                self._record(attempts, provider, False, "circuit_open", 0.0)
                continue

            started = self._clock()
            has_next = idx + 1 < len(candidates)
            try:
                raw_text = await asyncio.wait_for(
                    self._caller(provider, request),
                    timeout=provider.timeout_sec,
                )
            except TimeoutError:
                breaker.record_failure()
                self._record(
                    attempts, provider, False, "provider_timeout", self._elapsed_ms(started)
                )
                failed_calls += 1
                if has_next:
                    await self._wait_backoff(failed_calls, retry_after_sec=None)
                continue
            except ProviderError as exc:
                breaker.record_failure()
                reason = f"http_{exc.status_code}" if exc.status_code else str(exc)
                self._record(attempts, provider, False, reason, self._elapsed_ms(started))
                if not exc.retryable:
                    break
                failed_calls += 1
                if has_next:
                    await self._wait_backoff(failed_calls, retry_after_sec=exc.retry_after_sec)
                continue

            cleaned = strip_think_blocks(raw_text)
            if request.scrub_output:
                cleaned = scrub_secrets(cleaned)
            if request.scrub_pii:
                cleaned = scrub_pii(cleaned)

            parsed_json = None
            if request.require_json:
                validation = validate_json_output(cleaned)
                if not validation.passed:
                    # HTTP 200 empty/truncated JSON indicates silent upstream degradation.
                    breaker.record_failure()
                    self._record(
                        attempts, provider, False, validation.reason, self._elapsed_ms(started)
                    )
                    failed_calls += 1
                    if has_next:
                        await self._wait_backoff(failed_calls, retry_after_sec=None)
                    continue
                cleaned = validation.cleaned_text
                parsed_json = validation.payload

            breaker.record_success()
            self._record(attempts, provider, True, "ok", self._elapsed_ms(started))
            return RoutingResponse(
                provider_name=provider.name,
                model=provider.model,
                content=cleaned,
                parsed_json=parsed_json,
                attempts=tuple(attempts),
            )

        raise AllProvidersExhaustedError(tuple(attempts))

    def _record(
        self,
        attempts: list[AttemptRecord],
        provider: ProviderConfig,
        succeeded: bool,
        reason: str,
        latency_ms: float,
    ) -> None:
        entry = AttemptRecord(
            provider_name=provider.name,
            model=provider.model,
            succeeded=succeeded,
            reason=reason,
            latency_ms=latency_ms,
        )
        attempts.append(entry)
        if self._on_attempt is not None:
            self._on_attempt(entry)

    async def _wait_backoff(self, attempt_number: int, *, retry_after_sec: float | None) -> None:
        delay = 0.0
        if retry_after_sec is not None and retry_after_sec > 0:
            delay = min(retry_after_sec, self._max_backoff_sec)
        elif self._backoff_base_sec > 0:
            delay = min(self._backoff_base_sec * (2 ** (attempt_number - 1)), self._max_backoff_sec)
        if delay > 0:
            await self._sleep(delay)

    def _elapsed_ms(self, started: float) -> float:
        return round(max(0.0, (self._clock() - started) * 1000.0), 2)
