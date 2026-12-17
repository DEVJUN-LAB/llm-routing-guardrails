"""Tests for egress tag stripping, secret scrubbing, JSON validation, and RAG grounding."""

from llm_routing_guardrails import (
    scrub_pii,
    scrub_secrets,
    strip_think_blocks,
    validate_json_output,
    verify_grounded_citations,
)


def test_strip_think_blocks_removes_reasoning_traces() -> None:
    raw = "<think>internal step 1\nstep 2</think>\n{\"answer\": \"ok\"}"
    assert strip_think_blocks(raw) == '{"answer": "ok"}'
    assert strip_think_blocks("") == ""


def test_scrub_secrets_masks_api_keys_tokens_and_assignments() -> None:
    raw = (
        "key=sk-1234567890abcdefghijklmno "
        "gh=ghp_1234567890abcdefghij "
        "auth=Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 "
        "password='my-secret-value'"
    )
    cleaned = scrub_secrets(raw)
    assert "sk-1234567890" not in cleaned
    assert "ghp_1234567890" not in cleaned
    assert "eyJhbGci" not in cleaned
    assert "my-secret-value" not in cleaned
    assert "[REDACTED_API_KEY]" in cleaned
    assert "[REDACTED_GH_TOKEN]" in cleaned
    assert "Bearer [REDACTED_TOKEN]" in cleaned


def test_validate_json_output_accepts_fenced_json_after_think_strip() -> None:
    raw = '<think>checking</think>\n```json\n{"status": "healthy", "count": 2}\n```'
    result = validate_json_output(raw)
    assert result.passed is True
    assert result.payload == {"status": "healthy", "count": 2}


def test_validate_json_output_rejects_empty_and_truncated_json() -> None:
    assert validate_json_output("   ").passed is False
    assert validate_json_output("<think>only thought</think>").passed is False
    truncated = validate_json_output('{"status": "ok", "items": [1, ')
    assert truncated.passed is False
    assert truncated.reason.startswith("invalid_or_truncated_json:")


def test_verify_grounded_citations_handles_pass_fail_and_abstention() -> None:
    retrieved = {"doc1#c1", "doc1#c2"}

    ok = verify_grounded_citations(
        [{"claim": "Stateless HTTP avoids sticky sessions", "chunk_id": "doc1#c1"}],
        retrieved,
    )
    assert ok.passed is True

    abstain = verify_grounded_citations([], retrieved, status="insufficient_context")
    assert abstain.passed is True
    assert abstain.reason == "abstention_allowed"

    missing_claims = verify_grounded_citations([], retrieved)
    assert missing_claims.passed is False
    assert missing_claims.reason == "missing_claims"

    fabricated = verify_grounded_citations(
        [{"claim": "Made up fact", "chunk_id": "doc99#fake"}],
        retrieved,
    )
    assert fabricated.passed is False
    assert fabricated.invalid_refs == ("doc99#fake",)


def test_scrub_pii_masks_email_phone_and_id_patterns() -> None:
    raw = "mail=dev@example.com mobile=010-9876-5432 id=900101-1234567"
    cleaned = scrub_pii(raw)
    assert "dev@example.com" not in cleaned
    assert "010-9876-5432" not in cleaned
    assert "900101-1234567" not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_PHONE]" in cleaned
    assert "[REDACTED_ID]" in cleaned
