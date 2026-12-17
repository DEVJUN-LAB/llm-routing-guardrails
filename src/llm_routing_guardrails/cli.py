"""Zero-dependency CLI entrypoints for MCP ACI linting and egress text scrubbing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from llm_routing_guardrails.aci_lint import lint_mcp_tools
from llm_routing_guardrails.egress import scrub_pii, scrub_secrets, strip_think_blocks


def _load_manifest_tools(manifest_path: Path) -> list[dict[str, Any]]:
    raw: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return [{str(k): v for k, v in item.items()} for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict) and isinstance(raw.get("tools"), list):
        return [
            {str(k): v for k, v in item.items()}
            for item in raw["tools"]
            if isinstance(item, dict)
        ]
    raise ValueError("Manifest JSON must be a list of tool objects or {'tools': [...]}")


def _run_lint_mcp(args: argparse.Namespace) -> int:
    try:
        tools = _load_manifest_tools(Path(args.manifest_path))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Error loading manifest: {exc}", file=sys.stderr)
        return 1

    report = lint_mcp_tools(
        tools,
        max_tools=args.max_tools,
        max_schema_tokens=args.max_schema_tokens,
    )

    if args.format == "json":
        payload = {
            "passed": report.passed,
            "tool_count": report.tool_count,
            "estimated_schema_tokens": report.estimated_schema_tokens,
            "findings": [
                {
                    "code": f.code,
                    "severity": f.severity,
                    "tool_name": f.tool_name,
                    "message": f.message,
                }
                for f in report.findings
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report.passed else "FAIL"
        print(
            f"[{status}] tools={report.tool_count} "
            f"estimated_schema_tokens={report.estimated_schema_tokens}"
        )
        for finding in report.findings:
            scope = finding.tool_name or "manifest"
            print(f"  - [{finding.severity.upper()}] {finding.code} ({scope}): {finding.message}")

    return 0 if report.passed else 1


def _run_scrub_text(args: argparse.Namespace) -> int:
    text = sys.stdin.read()
    cleaned = scrub_secrets(strip_think_blocks(text))
    if args.pii:
        cleaned = scrub_pii(cleaned)
    sys.stdout.write(cleaned)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="llm-guardrails",
        description="CLI utilities for MCP manifest linting and LLM egress sanitization.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    lint_cmd = sub.add_parser(
        "lint-mcp",
        help="Audit an MCP tool manifest JSON file against ACI tool/token budgets.",
    )
    lint_cmd.add_argument("manifest_path", help="Path to JSON tool list or {'tools': [...]}")
    lint_cmd.add_argument("--max-tools", type=int, default=50, help="Maximum allowed tools")
    lint_cmd.add_argument(
        "--max-schema-tokens",
        type=int,
        default=12000,
        help="Estimated schema token budget",
    )
    lint_cmd.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format",
    )

    scrub_cmd = sub.add_parser(
        "scrub-text",
        help="Read stdin, strip <think> blocks, mask secrets, and optionally mask PII.",
    )
    scrub_cmd.add_argument(
        "--pii",
        action="store_true",
        help="Also mask emails, mobile numbers, and national ID patterns",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning process exit status."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "lint-mcp":
        return _run_lint_mcp(args)
    if args.command == "scrub-text":
        return _run_scrub_text(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
