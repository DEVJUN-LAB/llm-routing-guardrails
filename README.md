# llm-routing-guardrails

Zero-dependency Python 3.11+ reference implementation of production LLM routing, egress guardrails, idle-aware SSE streaming, and MCP ACI manifest linting.

프로덕션 LLM 게이트웨이와 MCP 서버 운영에서 반복적으로 발생하는 429 연쇄 실패, 스트리밍 행(Hang), `HTTP 200` 불량 출력(빈 응답·`<think>` 누출·잘린 JSON), MCP 도구 스키마 비대화를 제어하기 위해 표준 라이브러리만으로 작성한 레퍼런스 키트입니다.

## What It Solves

| Module | Problem Addressed | Mechanism |
|---|---|---|
| `circuit_breaker.py` | Repeated retries against an unhealthy upstream | Deterministic `CLOSED -> OPEN -> HALF_OPEN` state machine with injectable monotonic clock |
| `router.py` | Tier mismatch, 429 bursts, silent HTTP 200 truncation | Priority-ordered tier fallback across `FAST` / `BALANCED` / `REASONING` providers |
| `streaming.py` | Total `ReadTimeout` killing valid long streams | Separate per-chunk `idle_timeout_sec` and overall `total_timeout_sec` |
| `egress.py` | Reasoning leaks, ungrounded RAG claims, credential echoes | `<think>` stripping, secret scrubbing, JSON parser gate, `chunk_id` grounding verifier |
| `aci_lint.py` | Prompt bloat from naive 1:1 REST-to-MCP wrapping | Pre-deploy audit of tool count, estimated schema tokens, descriptions, and parameter fan-out |

## Quickstart

Requires Python 3.11+. No runtime dependencies or external API keys are needed to run the demo or test suite.

```bash
python -m pip install -e ".[dev]"
ruff check .
pytest -v
python examples/basic_routing.py
```

Without editable install:

```bash
PYTHONPATH=src python3 examples/basic_routing.py
```

## Usage Snapshot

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
    router = ResilientRouter(providers, fake_caller)
    res = await router.route(RoutingRequest(prompt="Summarize status", require_json=True))
    print(res.provider_name, res.parsed_json)

asyncio.run(main())
```

## Scope & Limitations

- **Single-process circuit state:** `CircuitBreaker` stores counters in memory; distributed gateways should back state with shared storage.
- **Transport agnostic:** `ResilientRouter` delegates HTTP/SDK calls to your async `caller` adapter so you can keep `httpx`, `aiohttp`, or vendor SDKs decoupled.
- **Schema token heuristic:** `aci_lint.py` estimates tokens as `ceil(len(minified_json) / 4)` for fast model-independent CI checks rather than bundling a tokenizer binary.

## Reference Architecture

Detailed production context and trade-offs behind each module are documented on DEVJUN:

- **Enterprise MCP Architecture Guide**: ACI · MCP · A2A 3-layer separation, Stateless Streamable HTTP, and central Gateway/OTel/Eval guardrails — [DEVJUN Guide](https://devjun.net/enterprise-mcp-architecture-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- **Production MCP Tool Design (ACI & Code Mode)**: Lessons from MCP-Bench, 5 ACI principles, and `@cloudflare/codemode` patterns — [Read the full breakdown](https://devjun.net/production-mcp-aci-code-mode-skill-md-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- **Multi-Provider LLM Routing Gateway**: 429 fallback, tier routing, SSE idle timeout vs total timeout separation, and HTTP 200 egress validation — [Architecture notes](https://devjun.net/multi-provider-llm-routing-gateway/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)

Additional internal notes live in [docs/architecture.md](docs/architecture.md).

## Contact

- DEVJUN (`https://devjun.net`) — `devjun@devjun.net`
- License: [MIT](LICENSE)
