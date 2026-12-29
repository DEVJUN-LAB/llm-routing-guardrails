# Contributing

기여해 주셔서 감사합니다. 이 저장소는 Python 3.11+ 표준 라이브러리만으로 동작하는 것을 원칙으로 합니다.

## 개발 환경

```bash
git clone https://github.com/DEVJUN-LAB/llm-routing-guardrails.git
cd llm-routing-guardrails
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
llm-guardrails --help
```

## 변경 전 확인

PR을 올리기 전에 아래 검사를 모두 통과시켜 주세요.

```bash
ruff check .
mypy --strict src
pytest -v --cov=llm_routing_guardrails
```

## Pull Request 가이드

- 변경은 작은 단위로 나누고, 동작이 바뀌면 테스트를 함께 추가해 주세요.
- failover·스트리밍 동작을 바꾸면 경계 조건(타임아웃, 빈 응답, 부분 실패) 테스트를 포함해 주세요.
- 사용법이 바뀌면 README와 CHANGELOG.md도 함께 갱신해 주세요.
- 런타임 의존성을 새로 추가하지 마세요. 필요하면 이슈에서 먼저 논의해 주세요.
- API 키, 토큰, 개인정보 등 시크릿을 코드·테스트·예시에 넣지 마세요.

## 이슈 제보

재현 단계, Python 버전과 OS, 기대한 동작과 실제 동작을 적어 주세요. 보안 취약점은 공개 이슈 대신 [SECURITY.md](SECURITY.md)의 절차로 제보해 주세요.
