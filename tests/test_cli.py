"""Tests for the zero-dependency CLI entrypoints."""

import io
import json
from pathlib import Path

from llm_routing_guardrails.cli import main


def test_cli_lint_mcp_passes_on_sample_manifest(capsys) -> None:
    manifest = Path(__file__).resolve().parent.parent / "examples" / "sample_mcp_manifest.json"
    code = main(["lint-mcp", str(manifest), "--format", "json"])
    out = capsys.readouterr().out
    payload = json.loads(out)

    assert code == 0
    assert payload["passed"] is True
    assert payload["tool_count"] == 3


def test_cli_lint_mcp_returns_nonzero_when_budget_exceeded(tmp_path: Path, capsys) -> None:
    bad_manifest = tmp_path / "tools.json"
    bad_manifest.write_text(
        json.dumps([{"name": f"t_{i}", "description": "short"} for i in range(4)]),
        encoding="utf-8",
    )

    code = main(["lint-mcp", str(bad_manifest), "--max-tools", "2"])
    out = capsys.readouterr().out

    assert code == 1
    assert "[FAIL]" in out
    assert "ACI_TOOL_COUNT_EXCEEDED" in out


def test_cli_lint_mcp_handles_missing_file(tmp_path: Path, capsys) -> None:
    code = main(["lint-mcp", str(tmp_path / "missing.json")])
    err = capsys.readouterr().err
    assert code == 1
    assert "Error loading manifest" in err


def test_cli_scrub_text_strips_think_secrets_and_pii(monkeypatch, capsys) -> None:
    sample = (
        "<think>hidden</think>\n"
        "Email user@example.com phone 010-1234-5678 key sk-1234567890abcdefghijklmn"
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(sample))

    code = main(["scrub-text", "--pii"])
    out = capsys.readouterr().out

    assert code == 0
    assert "hidden" not in out
    assert "user@example.com" not in out
    assert "010-1234-5678" not in out
    assert "sk-1234567890" not in out
    assert "[REDACTED_EMAIL]" in out
    assert "[REDACTED_PHONE]" in out
    assert "[REDACTED_API_KEY]" in out


def test_cli_lint_mcp_json_format_reports_failure_payload(tmp_path: Path, capsys) -> None:
    bad_manifest = tmp_path / "tools.json"
    bad_manifest.write_text(
        json.dumps(
            [
                {
                    "name": f"tool_{i}",
                    "description": "A sufficiently long tool description for linting.",
                }
                for i in range(4)
            ]
        ),
        encoding="utf-8",
    )

    code = main(
        ["lint-mcp", str(bad_manifest), "--max-tools", "2", "--format", "json"]
    )
    out = capsys.readouterr().out
    payload = json.loads(out)

    assert code == 1
    assert payload["passed"] is False
    assert payload["tool_count"] == 4
    assert isinstance(payload["estimated_schema_tokens"], int)
    assert payload["estimated_schema_tokens"] > 0
    assert len(payload["findings"]) == 1
    finding = payload["findings"][0]
    assert finding["code"] == "ACI_TOOL_COUNT_EXCEEDED"
    assert finding["severity"] == "error"
    assert finding["tool_name"] is None
    assert "4 tools" in finding["message"]
    assert "limit 2" in finding["message"]


def test_cli_lint_mcp_json_format_reports_token_budget_failure(
    tmp_path: Path, capsys
) -> None:
    manifest = tmp_path / "tools.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "name": "search",
                    "description": "A sufficiently long tool description for linting.",
                }
            ]
        ),
        encoding="utf-8",
    )

    code = main(
        ["lint-mcp", str(manifest), "--max-schema-tokens", "1", "--format", "json"]
    )
    payload = json.loads(capsys.readouterr().out)

    assert code == 1
    assert payload["passed"] is False
    assert [f["code"] for f in payload["findings"]] == ["ACI_SCHEMA_TOKEN_BUDGET"]
    assert payload["findings"][0]["severity"] == "error"
