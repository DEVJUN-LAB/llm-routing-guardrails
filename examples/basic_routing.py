"""Self-contained demo showcasing failover routing, egress checks, streaming, and ACI lint."""

from __future__ import annotations

import asyncio
import json

from llm_routing_guardrails import (
    ModelTier,
    ProviderConfig,
    ProviderError,
    ResilientRouter,
    RoutingRequest,
    lint_mcp_tools,
    verify_grounded_citations,
)


async def simulated_caller(provider: ProviderConfig, request: RoutingRequest) -> str:
    """Simulate real production failure modes without external API calls."""
    if provider.name == "primary-fast":
        raise ProviderError("upstream rate limit", status_code=429, retryable=True)
    if provider.name == "primary-balanced":
        return '{"summary": "truncated json response'
    return (
        "<think>verify schema before answering</think>\n"
        '{"summary": "routed cleanly", "token_preview": "sk-1234567890abcdefghijklmn"}'
    )


async def main() -> None:
    providers = [
        ProviderConfig(name="primary-fast", model="fast-a", tier=ModelTier.BALANCED, priority=1),
        ProviderConfig(name="primary-balanced", model="bal-a", tier=ModelTier.BALANCED, priority=2),
        ProviderConfig(name="backup-balanced", model="bal-b", tier=ModelTier.BALANCED, priority=3),
    ]
    router = ResilientRouter(providers, simulated_caller, failure_threshold=2)

    response = await router.route(
        RoutingRequest(prompt="Return status JSON", tier=ModelTier.BALANCED, require_json=True)
    )

    citation_check = verify_grounded_citations(
        claims=[{"claim": "Stateless Streamable HTTP skips sticky sessions", "chunk_id": "mcp#2"}],
        retrieved_chunk_ids={"mcp#1", "mcp#2"},
    )

    aci_report = lint_mcp_tools(
        [
            {
                "name": "triage_incident",
                "description": (
                    "Collect service error logs and recent deployments for triage. "
                    "Skip for billing queries."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string", "description": "Target microservice name"},
                        "window_min": {"type": "integer", "description": "Lookback window"},
                    },
                },
            }
        ]
    )

    print(
        json.dumps(
            {
                "selected_provider": response.provider_name,
                "attempts": [
                    {"provider": a.provider_name, "ok": a.succeeded, "reason": a.reason}
                    for a in response.attempts
                ],
                "sanitized_payload": response.parsed_json,
                "citation_guard_passed": citation_check.passed,
                "aci_lint": {
                    "passed": aci_report.passed,
                    "tool_count": aci_report.tool_count,
                    "estimated_schema_tokens": aci_report.estimated_schema_tokens,
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
