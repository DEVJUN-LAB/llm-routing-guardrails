# Changelog

All notable changes to `llm-routing-guardrails` are documented in this file.

## [0.3.0] - 2026-12-28

### Added
- Copy-ready GitHub Actions example (`examples/github-action-aci-lint.yml`) that runs `llm-guardrails lint-mcp --max-tools 50 --max-schema-tokens 12000 --format json` on pull requests, plus README instructions for adapting the manifest path and budgets. The `--format json` option itself shipped in 0.2.0 and is unchanged; this release adds failure-payload tests for it (tool-count and schema-token budget violations: `passed: false`, findings structure, exit code 1).
- README Background Articles links to the production MCP gateway and enterprise local LLM (hybrid LiteLLM) articles on devjun.net.

## [0.2.0] - 2026-12-17

### Added
- `llm-guardrails` zero-dependency CLI (`lint-mcp` with text/JSON output and CI exit codes, `scrub-text` stdin filter).
- `scrub_pii()` egress helper for emails, mobile numbers, and national ID patterns, plus `RoutingRequest.scrub_pii`.
- `ResilientRouter` observability callback (`on_attempt`), bounded `Retry-After` / exponential backoff (`backoff_base_sec`, `max_backoff_sec`), and injectable async `sleep`.
- PEP 561 `py.typed` marker and strict `mypy --strict src` + `pytest-cov` CI verification.
- Thin OpenAI-compatible `urllib` adapter example (`examples/openai_compatible_adapter.py`) and sample MCP manifest (`examples/sample_mcp_manifest.json`).
- Governance docs (`SECURITY.md`, `CHANGELOG.md`, `docs/failure-modes.md`) and GitHub Release metadata.

## [0.1.0] - 2026-12-17

### Added
- Initial release with `CircuitBreaker`, `ResilientRouter`, `guarded_stream`, egress guards (`strip_think_blocks`, `scrub_secrets`, `validate_json_output`, `verify_grounded_citations`), `lint_mcp_tools`, 17 unit tests, and `examples/basic_routing.py`.
