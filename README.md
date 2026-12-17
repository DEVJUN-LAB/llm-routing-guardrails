# llm-routing-guardrails

[![CI](https://github.com/DEVJUN-LAB/llm-routing-guardrails/actions/workflows/ci.yml/badge.svg)](https://github.com/DEVJUN-LAB/llm-routing-guardrails/actions/workflows/ci.yml)

Zero-dependency Python 3.11+ reference implementation and CLI for production LLM routing, idle-aware SSE streaming, deterministic egress guardrails, and MCP ACI tool-budget linting.

프로덕션 LLM 게이트웨이와 MCP 서버 운영에서 반복적으로 발생하는 429 연쇄 실패, 스트리밍 행(Hang), `HTTP 200` 불량 출력(빈 응답·`<think>` 누출·잘린 JSON), MCP 도구 스키마 비대화를 표준 라이브러리만으로 검증·제어하는 오픈소스 레퍼런스 키트입니다.

## What It Solves

| Module | Problem Addressed | Mechanism |
|---|---|---|
| `circuit_breaker.py` | Repeated retries against an unhealthy upstream | Deterministic `CLOSED -> OPEN -> HALF_OPEN` state machine with injectable monotonic clock |
| `router.py` | Tier mismatch, 429 bursts, silent HTTP 200 truncation | Priority failover across `FAST`/`BALANCED`/`REASONING`, `Retry-After`/backoff, `on_attempt` hook |
| `streaming.py` | Total `ReadTimeout` killing valid long streams | Separate per-chunk `idle_timeout_sec` and overall `total_timeout_sec` |
| `egress.py` | Reasoning leaks, ungrounded RAG claims, secrets/PII | `<think>` strip, secret/PII masking, JSON gate, `chunk_id` grounding verifier |
| `aci_lint.py` | Prompt bloat from naive 1:1 REST-to-MCP wrapping | Pre-deploy audit of tool count, schema tokens, descriptions, and param fan-out |
| `cli.py` | Running MCP schema checks directly in CI | `llm-guardrails lint-mcp` (`0` pass / `1` fail) and `llm-guardrails scrub-text` |

## Quickstart

Requires Python 3.11+. Zero third-party runtime dependencies or live API keys are needed.

```bash
python -m pip install -e ".[dev]"
ruff check .
mypy --strict src
pytest -v --cov=llm_routing_guardrails
python examples/basic_routing.py
```

### CLI Usage (`v0.2.0+`)

Audit an MCP tool manifest in CI (exits `1` if tool count or schema token budgets are exceeded):

```bash
llm-guardrails lint-mcp examples/sample_mcp_manifest.json --max-tools 50 --max-schema-tokens 12000
llm-guardrails lint-mcp examples/sample_mcp_manifest.json --format json
```

Sanitize leaked `<think>` tags, API keys, and PII from stdin:

```bash
echo '<think>trace</think>Contact devjun@devjun.net with key sk-1234567890abcdefghijklmn' | llm-guardrails scrub-text --pii
```

## Library Usage Snapshot

```python
import asyncio
from llm_routing_guardrails import (
    ModelTier,
    ProviderConfig,
    ResilientRouter,
    RoutingRequest,
)

providers = [
    ProviderConfig(name="primary", model="model-a", tier=ModelTier.BALANCED, priority=1),
    ProviderConfig(name="backup", model="model-b", tier=ModelTier.BALANCED, priority=2),
]

async def fake_caller(provider, request):
    return '{"status": "ok", "provider": "' + provider.name + '"}'

async def main():
    router = ResilientRouter(
        providers,
        fake_caller,
        on_attempt=lambda a: print(f"{a.provider_name}: {a.reason} ({a.latency_ms}ms)"),
    )
    res = await router.route(RoutingRequest(prompt="Summarize status", require_json=True))
    print(res.provider_name, res.parsed_json)

asyncio.run(main())
```

For an HTTP adapter example using Python's built-in `urllib.request`, see [examples/openai_compatible_adapter.py](examples/openai_compatible_adapter.py).

## Scope, Failure Modes & Security

- **Design limits & trade-offs:** Read [docs/failure-modes.md](docs/failure-modes.md) and [docs/architecture.md](docs/architecture.md) for multi-worker circuit breaker caveats, latency budgets, and regex limitations.
- **Security disclosures:** See [SECURITY.md](SECURITY.md) (`devjun@devjun.net`).
- **Release history:** See [CHANGELOG.md](CHANGELOG.md).

## Reference Architecture

Detailed production context and trade-offs behind each module are documented on DEVJUN:

- **Enterprise MCP Architecture Guide**: ACI · MCP · A2A 3-layer separation, Stateless Streamable HTTP, and central Gateway/OTel/Eval guardrails — [DEVJUN Guide](https://devjun.net/enterprise-mcp-architecture-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- **Production MCP Tool Design (ACI & Code Mode)**: Lessons from MCP-Bench, 5 ACI principles, and `@cloudflare/codemode` patterns — [Read the full breakdown](https://devjun.net/production-mcp-aci-code-mode-skill-md-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- **Multi-Provider LLM Routing Gateway**: 429 fallback, tier routing, SSE idle timeout vs total timeout separation, and HTTP 200 egress validation — [Architecture notes](https://devjun.net/multi-provider-llm-routing-gateway/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)

## Contact

- DEVJUN (`https://devjun.net`) — `devjun@devjun.net`
- License: [MIT](LICENSE)
