"""Core immutable data models and error types."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ModelTier(StrEnum):
    """Logical routing tiers mapped to concrete provider models."""

    FAST = "fast"
    BALANCED = "balanced"
    REASONING = "reasoning"


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    """Configuration for a single upstream LLM provider target."""

    name: str
    model: str
    tier: ModelTier
    priority: int = 100
    timeout_sec: float = 30.0


@dataclass(frozen=True, slots=True)
class RoutingRequest:
    """Normalized request routed across tier-matched providers."""

    prompt: str
    tier: ModelTier = ModelTier.BALANCED
    require_json: bool = False
    scrub_output: bool = True
    scrub_pii: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    """Audit record for a single provider attempt during routing."""

    provider_name: str
    model: str
    succeeded: bool
    reason: str
    latency_ms: float


@dataclass(frozen=True, slots=True)
class RoutingResponse:
    """Successful response returned after egress sanitization and validation."""

    provider_name: str
    model: str
    content: str
    parsed_json: Any | None = None
    attempts: tuple[AttemptRecord, ...] = ()


class ProviderError(Exception):
    """Upstream failure raised by a provider adapter."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = True,
        retry_after_sec: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after_sec = retry_after_sec


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Structured result from egress JSON or RAG grounding validators."""

    passed: bool
    reason: str
    cleaned_text: str = ""
    payload: Any | None = None
    invalid_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AciFinding:
    """Single rule violation or warning emitted by the MCP ACI linter."""

    code: str
    severity: str
    tool_name: str | None
    message: str


@dataclass(frozen=True, slots=True)
class AciLintReport:
    """Aggregated audit report for an MCP tool manifest."""

    tool_count: int
    estimated_schema_tokens: int
    passed: bool
    findings: tuple[AciFinding, ...] = ()
