"""Egress guards for reasoning-tag stripping, secrets, JSON syntax, and RAG citations."""

from __future__ import annotations

import json
import re
from typing import Any

from llm_routing_guardrails.models import ValidationResult

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCED_JSON_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}"), "Bearer [REDACTED_TOKEN]"),
    (
        re.compile(r"(?i)(password|secret|api_key|token)\s*=\s*['\"][^'\"]+['\"]"),
        r"\1='[REDACTED]'",
    ),
)


_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b01[016789]-\d{3,4}-\d{4}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"\b\d{6}-[1-4]\d{6}\b"), "[REDACTED_ID]"),
)


def strip_think_blocks(text: str) -> str:
    """Remove leaked <think>...</think> reasoning traces before returning output."""
    if not text:
        return ""
    return _THINK_BLOCK_RE.sub("", text).strip()


def scrub_secrets(text: str) -> str:
    """Mask common credential and bearer-token patterns in model output."""
    cleaned = text
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def scrub_pii(text: str) -> str:
    """Mask common email, mobile phone, and KR national ID patterns."""
    cleaned = text
    for pattern, replacement in _PII_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def validate_json_output(text: str) -> ValidationResult:
    """Validate that HTTP 200 output contains complete, non-empty JSON."""
    stripped = strip_think_blocks(text)
    if not stripped:
        return ValidationResult(
            passed=False,
            reason="empty_response",
            cleaned_text="",
        )

    match = _FENCED_JSON_RE.match(stripped)
    candidate = match.group(1).strip() if match else stripped
    if not candidate:
        return ValidationResult(
            passed=False,
            reason="empty_json_fence",
            cleaned_text="",
        )

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        return ValidationResult(
            passed=False,
            reason=f"invalid_or_truncated_json:{exc.msg}",
            cleaned_text=candidate,
        )

    return ValidationResult(
        passed=True,
        reason="ok",
        cleaned_text=candidate,
        payload=parsed,
    )


def verify_grounded_citations(
    claims: list[dict[str, Any]],
    retrieved_chunk_ids: set[str],
    *,
    status: str = "answered",
) -> ValidationResult:
    """Verify every claim binds to an ID actually returned by retrieval."""
    if status == "insufficient_context":
        return ValidationResult(passed=True, reason="abstention_allowed")

    if not claims:
        return ValidationResult(passed=False, reason="missing_claims")

    invalid_refs = tuple(
        str(c.get("chunk_id"))
        for c in claims
        if not c.get("chunk_id") or c.get("chunk_id") not in retrieved_chunk_ids
    )
    if invalid_refs:
        return ValidationResult(
            passed=False,
            reason="ungrounded_chunk_id",
            invalid_refs=invalid_refs,
        )

    return ValidationResult(passed=True, reason="grounded", payload=claims)
