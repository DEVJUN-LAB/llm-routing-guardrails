"""Static Agent-Computer Interface (ACI) linter for MCP tool manifests."""

from __future__ import annotations

import json
import math
from typing import Any

from llm_routing_guardrails.models import AciFinding, AciLintReport


def estimate_schema_tokens(tools: list[dict[str, Any]]) -> int:
    """Estimate serialized JSON schema token footprint using a 4-chars-per-token heuristic."""
    serialized = json.dumps(tools, ensure_ascii=False, separators=(",", ":"))
    return math.ceil(len(serialized) / 4)


def lint_mcp_tools(
    tools: list[dict[str, Any]],
    *,
    max_tools: int = 50,
    max_schema_tokens: int = 12000,
    min_description_chars: int = 20,
    max_params_per_tool: int = 8,
) -> AciLintReport:
    """Audit an MCP tool manifest for schema bloat and weak tool descriptions."""
    findings: list[AciFinding] = []
    tool_count = len(tools)
    schema_tokens = estimate_schema_tokens(tools)

    if tool_count > max_tools:
        findings.append(
            AciFinding(
                code="ACI_TOOL_COUNT_EXCEEDED",
                severity="error",
                tool_name=None,
                message=(
                    f"Manifest defines {tool_count} tools (limit {max_tools}); "
                    "consolidate CRUD tools or migrate to sandboxed Code Mode."
                ),
            )
        )

    if schema_tokens > max_schema_tokens:
        findings.append(
            AciFinding(
                code="ACI_SCHEMA_TOKEN_BUDGET",
                severity="error",
                tool_name=None,
                message=(
                    f"Tool schema overhead is ~{schema_tokens} tokens "
                    f"(budget {max_schema_tokens}); trim unused parameters."
                ),
            )
        )

    for index, tool in enumerate(tools):
        name = str(tool.get("name") or f"<unnamed:{index}>")
        description = str(tool.get("description") or "").strip()
        if len(description) < min_description_chars:
            findings.append(
                AciFinding(
                    code="ACI_WEAK_DESCRIPTION",
                    severity="warning",
                    tool_name=name,
                    message=(
                        f"Tool description is {len(description)} chars "
                        f"(minimum {min_description_chars}); include trigger/skip conditions."
                    ),
                )
            )

        schema = tool.get("inputSchema") or tool.get("parameters") or {}
        properties = schema.get("properties") if isinstance(schema, dict) else {}
        if isinstance(properties, dict):
            if len(properties) > max_params_per_tool:
                findings.append(
                    AciFinding(
                        code="ACI_EXCESSIVE_PARAMS",
                        severity="warning",
                        tool_name=name,
                        message=(
                            f"Tool exposes {len(properties)} parameters "
                            f"(recommended <= {max_params_per_tool}); split by scenario."
                        ),
                    )
                )

            for param_name, param_spec in properties.items():
                param_desc = ""
                if isinstance(param_spec, dict):
                    param_desc = str(param_spec.get("description") or "").strip()
                if not param_desc:
                    findings.append(
                        AciFinding(
                            code="ACI_UNDOCUMENTED_PARAM",
                            severity="warning",
                            tool_name=name,
                            message=f"Parameter '{param_name}' is missing a description.",
                        )
                    )

    has_error = any(f.severity == "error" for f in findings)
    return AciLintReport(
        tool_count=tool_count,
        estimated_schema_tokens=schema_tokens,
        passed=not has_error,
        findings=tuple(findings),
    )
