# Architecture Overview

`llm-routing-guardrails` isolates four failure modes commonly hit when moving LLM and MCP integrations from local notebooks into production backends.

## 1. Multi-Provider Routing & Circuit Breaking (`router.py`, `circuit_breaker.py`)

Single-provider wrappers stall during 429 burst throttling or prolonged upstream outages. `ResilientRouter` orders tier-matched providers by `priority`, consults a per-provider `CircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN`), and automatically fails over on retryable `ProviderError`s, timeouts, or egress validation failures.

- **Tradeoff:** Circuit state is kept in process memory (`dict[str, CircuitBreaker]`). In multi-worker deployments, move state transitions behind Redis or an external gateway if cross-worker synchronization is required.

## 2. Idle-Aware Streaming (`streaming.py`)

Setting a short HTTP `ReadTimeout` kills legitimate long reasoning streams, while disabling it leaves hung connections occupying worker slots indefinitely. `guarded_stream()` separates two distinct budgets:

- `idle_timeout_sec`: Maximum allowed silence between consecutive chunks.
- `total_timeout_sec`: Hard wall-clock deadline across the entire response.

## 3. Deterministic Egress Guardrails (`egress.py`)

Upstream providers can return `HTTP 200 OK` with empty text, leaked `<think>...</think>` blocks, truncated JSON, API secrets echoed from context, or ungrounded RAG chunk identifiers.

- `ResilientRouter` treats malformed JSON on `require_json=True` as a retryable degradation and records a breaker failure so traffic shifts away from a broken endpoint.
- `verify_grounded_citations()` enforces explicit abstention (`status="insufficient_context"`) or verifies that every claim cites a `chunk_id` present in the retrieval set.

## 4. MCP ACI Tool-Budget Linter (`aci_lint.py`)

Wrapping dozens of raw REST endpoints 1:1 into MCP tool definitions inflates prompt token overhead and increases tool-selection errors. `lint_mcp_tools()` performs static pre-deployment checks on tool count (`<= 50`), serialized JSON schema token budget (`<= 12,000` tokens by default heuristic), parameter fan-out (`<= 8`), and parameter descriptions.

## Related Reference Guides

- [Enterprise MCP & AI Agent Architecture Guide](https://devjun.net/enterprise-mcp-architecture-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Production MCP Tool Design: ACI & Code Mode](https://devjun.net/production-mcp-aci-code-mode-skill-md-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Multi-Provider LLM Routing Gateway](https://devjun.net/multi-provider-llm-routing-gateway/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
