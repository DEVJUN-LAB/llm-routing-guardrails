"""Tests for the static MCP ACI tool-budget linter."""

from llm_routing_guardrails import lint_mcp_tools


def _healthy_tool(name: str = "search_orders") -> dict:
    return {
        "name": name,
        "description": "Search customer orders by status or date window. Skip for invoice PDFs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Order fulfillment state"},
                "limit": {"type": "integer", "description": "Maximum records to return"},
            },
        },
    }


def test_healthy_manifest_passes_with_zero_findings() -> None:
    report = lint_mcp_tools([_healthy_tool()])
    assert report.passed is True
    assert report.tool_count == 1
    assert report.findings == ()


def test_oversized_manifest_and_undocumented_params_emit_expected_findings() -> None:
    tools = [_healthy_tool(f"tool_{i}") for i in range(51)]
    tools[0] = {
        "name": "bloated_crud_tool",
        "description": "Too short",
        "inputSchema": {
            "type": "object",
            "properties": {f"field_{i}": {"type": "string"} for i in range(10)},
        },
    }

    report = lint_mcp_tools(tools, max_tools=50, max_schema_tokens=5000)
    codes = {f.code for f in report.findings}
    assert report.passed is False
    assert "ACI_TOOL_COUNT_EXCEEDED" in codes
    assert "ACI_WEAK_DESCRIPTION" in codes
    assert "ACI_EXCESSIVE_PARAMS" in codes
    assert "ACI_UNDOCUMENTED_PARAM" in codes
