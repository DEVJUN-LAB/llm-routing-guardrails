"""Idle-aware async stream wrapper separating inter-chunk stall from total runtime."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator


class StreamIdleTimeoutError(TimeoutError):
    """Raised when an upstream stream stops emitting chunks beyond idle_timeout_sec."""


class StreamTotalTimeoutError(TimeoutError):
    """Raised when total stream wall-clock runtime exceeds total_timeout_sec."""


async def guarded_stream(
    chunks: AsyncIterator[str],
    *,
    idle_timeout_sec: float = 10.0,
    total_timeout_sec: float = 120.0,
) -> AsyncIterator[str]:
    """Yield chunks while enforcing both per-chunk idle timeout and total deadline."""
    if idle_timeout_sec <= 0 or total_timeout_sec <= 0:
        raise ValueError("Timeouts must be positive numbers")

    started_at = time.monotonic()
    iterator = aiter(chunks)

    while True:
        elapsed = time.monotonic() - started_at
        remaining_total = total_timeout_sec - elapsed
        if remaining_total <= 0:
            raise StreamTotalTimeoutError(
                f"Stream exceeded total deadline of {total_timeout_sec:.2f}s"
            )

        wait_budget = min(idle_timeout_sec, remaining_total)
        try:
            chunk = await asyncio.wait_for(anext(iterator), timeout=wait_budget)
        except StopAsyncIteration:
            break
        except TimeoutError as exc:
            if (time.monotonic() - started_at) >= total_timeout_sec:
                raise StreamTotalTimeoutError(
                    f"Stream exceeded total deadline of {total_timeout_sec:.2f}s"
                ) from exc
            raise StreamIdleTimeoutError(
                f"No chunk received within idle budget of {idle_timeout_sec:.2f}s"
            ) from exc

        yield chunk
