"""Tests for CircuitBreaker state transitions using a deterministic clock."""

import pytest

from llm_routing_guardrails import CircuitBreaker, CircuitState


class FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_breaker_opens_on_threshold_and_closes_after_half_open_success() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=2, recovery_timeout_sec=10.0, clock=clock)

    assert breaker.state is CircuitState.CLOSED
    assert breaker.allow_request() is True

    breaker.record_failure()
    assert breaker.state is CircuitState.CLOSED

    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN
    assert breaker.allow_request() is False

    clock.advance(9.9)
    assert breaker.state is CircuitState.OPEN
    assert breaker.allow_request() is False

    clock.advance(0.2)
    assert breaker.state is CircuitState.HALF_OPEN
    assert breaker.allow_request() is True
    # Only one probe call should be allowed while half-open is in flight.
    assert breaker.allow_request() is False

    breaker.record_success()
    assert breaker.state is CircuitState.CLOSED
    assert breaker.allow_request() is True


def test_half_open_failure_reopens_circuit_for_another_cooldown() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=1, recovery_timeout_sec=5.0, clock=clock)

    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN

    clock.advance(5.0)
    assert breaker.state is CircuitState.HALF_OPEN
    assert breaker.allow_request() is True

    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN
    assert breaker.allow_request() is False

    clock.advance(5.0)
    assert breaker.state is CircuitState.HALF_OPEN


def test_invalid_thresholds_raise_value_error() -> None:
    with pytest.raises(ValueError):
        CircuitBreaker(failure_threshold=0)
    with pytest.raises(ValueError):
        CircuitBreaker(recovery_timeout_sec=-1.0)
