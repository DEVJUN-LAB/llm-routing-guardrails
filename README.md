# llm-routing-guardrails

[![CI](https://github.com/DEVJUN-LAB/llm-routing-guardrails/actions/workflows/ci.yml/badge.svg)](https://github.com/DEVJUN-LAB/llm-routing-guardrails/actions/workflows/ci.yml)

로컬 개발 환경에서는 정상 동작하던 LLM 호출 코드가 운영 트래픽에서 흔히 멈추는 네 가지 지점(배치 구간 `429` 연쇄 실패, 긴 SSE 응답에서의 `ReadTimeout` 오탐, `HTTP 200`과 함께 내려오는 빈 응답·`<think>` 태그·잘린 JSON, 그리고 MCP 도구 스키마 비대화)을 제어하기 위한 Python 3.11+ 라이브러리와 CLI입니다.

외부 런타임 패키지 설치나 API 키 없이 표준 라이브러리만으로 동작합니다.

## Modules

| File | Responsibility | Notes |
|---|---|---|
| `circuit_breaker.py` | `CLOSED -> OPEN -> HALF_OPEN` 서킷 브레이커 | 단조 시계(`clock`) 주입 지원 |
| `router.py` | 티어(`FAST`/`BALANCED`/`REASONING`) 기반 우선순위 폴백 | `Retry-After` 존중, 지수 백오프, `on_attempt` 훅 |
| `streaming.py` | 청크 간 `idle_timeout_sec`과 전체 `total_timeout_sec` 분리 | 장문 추론 스트림의 조기 끊김 방지 |
| `egress.py` | `<think>` 제거, 시크릿/PII 마스킹, JSON 검증, `chunk_id` 인용 대조 | 불량 JSON을 재시도 가능 장애로 취급 가능 |
| `aci_lint.py` | MCP 도구 매니페스트 정적 검사 | 도구 수 50개·토큰 상한·설명 누락 점검 |
| `cli.py` | CI 파이프라인용 커맨드라인 실행기 | `llm-guardrails lint-mcp`, `scrub-text` |

## Installation & Verification

```bash
git clone https://github.com/DEVJUN-LAB/llm-routing-guardrails.git
cd llm-routing-guardrails
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
ruff check .
mypy --strict src
pytest -v --cov=llm_routing_guardrails
python examples/basic_routing.py
```

## CLI Check in CI

MCP 도구 매니페스트가 토큰 예산을 넘거나 설명이 빠졌을 때 종료 코드 `1`을 반환합니다.

```bash
llm-guardrails lint-mcp examples/sample_mcp_manifest.json --max-tools 50 --max-schema-tokens 12000
llm-guardrails lint-mcp examples/sample_mcp_manifest.json --format json
```

### GitHub Actions 예시

PR에서 MCP 매니페스트의 도구 수·스키마 토큰 상한을 검사하려면 [examples/github-action-aci-lint.yml](examples/github-action-aci-lint.yml)을 자기 저장소의 `.github/workflows/aci-lint.yml`로 복사합니다.

1. 파일 상단의 `MCP_MANIFEST`와 `pull_request.paths`를 자기 매니페스트 경로로 바꿉니다(도구 객체 리스트 또는 `{"tools": [...]}` 형식).
2. 필요하면 `--max-tools 50`, `--max-schema-tokens 12000` 상한을 조정합니다.
3. 예시는 Python 3.12에서 이 저장소를 설치한 뒤 `llm-guardrails lint-mcp "$MCP_MANIFEST" --max-tools 50 --max-schema-tokens 12000 --format json`을 실행합니다. JSON 리포트(`passed`, `tool_count`, `estimated_schema_tokens`, `findings`)가 작업 로그에 남고, 상한을 넘으면 종료 코드 `1`로 체크가 실패합니다.

표준 입력에서 `<think>` 블록과 API 키·개인정보 패턴을 치환하려면 아래처럼 실행합니다.

```bash
echo '<think>trace</think>Contact devjun@devjun.net key=sk-1234567890abcdefghijklmn' | llm-guardrails scrub-text --pii
```

## Python Example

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

실제 OpenAI 호환 엔드포인트(`urllib.request` + `Retry-After` 파싱) 연결 구조는 [examples/openai_compatible_adapter.py](examples/openai_compatible_adapter.py)에 분리해 두었습니다.

## Caveats & Design Boundaries

이 라이브러리는 단일 프로세스 메모리 상태와 정규식 휴리스틱을 사용합니다. 멀티 워커 공유 서킷 브레이커나 고대역폭 프록시 등 쓰지 말아야 할 경우는 [docs/failure-modes.md](docs/failure-modes.md)와 [docs/architecture.md](docs/architecture.md)에 적었습니다.

- Security policy: [SECURITY.md](SECURITY.md) (`devjun@devjun.net`)
- Release notes: [CHANGELOG.md](CHANGELOG.md)

## Background Articles

- [Multi-Provider LLM Routing Gateway](https://devjun.net/multi-provider-llm-routing-gateway/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Production MCP Tool Design (ACI & Code Mode)](https://devjun.net/production-mcp-aci-code-mode-skill-md-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Enterprise MCP & AI Agent Architecture Guide](https://devjun.net/enterprise-mcp-architecture-guide/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Production MCP Gateway, A2A, OTel & Eval Pipeline](https://devjun.net/production-mcp-gateway-a2a-otel-eval-pipeline/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)
- [Enterprise Local LLM Adoption #1: Hybrid LiteLLM Architecture](https://devjun.net/enterprise-local-llm-adoption-ep1-why-hybrid-litellm-architecture/?utm_source=github&utm_medium=readme&utm_campaign=mcp_hub)

## Contact & License

- DEVJUN (`https://devjun.net`, `devjun@devjun.net`)
- [MIT License](LICENSE)
