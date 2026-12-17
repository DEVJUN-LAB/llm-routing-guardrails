"""Tests for idle-aware SSE streaming timeouts."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from llm_routing_guardrails import (
    StreamIdleTimeoutError,
    StreamTotalTimeoutError,
    guarded_stream,
)


async def _emit(delays_and_chunks: list[tuple[float, str]]) -> AsyncIterator[str]:
    for delay, chunk in delays_and_chunks:
        await asyncio.sleep(delay)
        yield chunk


def test_guarded_stream_allows_slow_but_continuous_chunks() -> None:
    async def run() -> list[str]:
        stream = _emit([(0.03, "a"), (0.03, "b"), (0.03, "c")])
        return [
            c
            async for c in guarded_stream(stream, idle_timeout_sec=0.08, total_timeout_sec=0.5)
        ]

    assert asyncio.run(run()) == ["a", "b", "c"]


def test_guarded_stream_raises_idle_timeout_on_stalled_chunk() -> None:
    async def run() -> list[str]:
        stream = _emit([(0.01, "first"), (0.15, "never")])
        return [
            c
            async for c in guarded_stream(stream, idle_timeout_sec=0.05, total_timeout_sec=1.0)
        ]

    with pytest.raises(StreamIdleTimeoutError):
        asyncio.run(run())


def test_guarded_stream_raises_total_timeout_when_deadline_expires() -> None:
    async def run() -> list[str]:
        stream = _emit([(0.03, "1"), (0.03, "2"), (0.03, "3"), (0.03, "4")])
        return [
            c
            async for c in guarded_stream(stream, idle_timeout_sec=0.08, total_timeout_sec=0.07)
        ]

    with pytest.raises(StreamTotalTimeoutError):
        asyncio.run(run())
