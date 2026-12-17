"""Thread-free deterministic circuit breaker for upstream LLM providers."""

from __future__ import annotations

import time
from collections.abc import Callable
from enum import StrEnum


class CircuitState(StrEnum):
    """Standard three-state circuit breaker lifecycle."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Tracks consecutive upstream failures and enforces cooldown windows."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        recovery_timeout_sec: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_timeout_sec < 0:
            raise ValueError("recovery_timeout_sec must be >= 0")

        self.failure_threshold = failure_threshold
        self.recovery_timeout_sec = recovery_timeout_sec
        self._clock = clock
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._half_open_probe_in_flight = False

    @property
    def state(self) -> CircuitState:
        """Current effective breaker state, accounting for cooldown expiration."""
        if (
            self._state is CircuitState.OPEN
            and self._opened_at is not None
            and (self._clock() - self._opened_at) >= self.recovery_timeout_sec
        ):
            return CircuitState.HALF_OPEN
        return self._state

    def allow_request(self) -> bool:
        """Return True if a call may proceed under the current breaker state."""
        current = self.state
        if current is CircuitState.CLOSED:
            return True
        if current is CircuitState.OPEN:
            return False

        if self._state is CircuitState.OPEN:
            self._state = CircuitState.HALF_OPEN
            self._half_open_probe_in_flight = False

        if not self._half_open_probe_in_flight:
            self._half_open_probe_in_flight = True
            return True
        return False

    def record_success(self) -> None:
        """Reset failure tracking and close the circuit."""
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at = None
        self._half_open_probe_in_flight = False

    def record_failure(self) -> None:
        """Record a failure and open the circuit when threshold or probe fails."""
        current = self.state
        if current is CircuitState.HALF_OPEN:
            self._trip()
            return

        self._failure_count += 1
        if self._failure_count >= self.failure_threshold:
            self._trip()

    def _trip(self) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = self._clock()
        self._half_open_probe_in_flight = False
