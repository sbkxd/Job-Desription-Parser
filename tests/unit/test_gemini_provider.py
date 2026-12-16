"""Unit tests for the central Gemini AI provider, response parser, prompt manager, and LLM node."""

import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.genai import errors as genai_errors

from app.ai import (
    DEFAULT_GEMINI_MODEL,
    GeminiProvider,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMSafetyError,
    LLMTimeoutError,
    LLMValidationError,
    PromptManager,
    ResponseParser,
)
from app.orchestration.nodes.llm_resolution_node import llm_resolution_node
from app.orchestration.schemas.schemas import (
    AmbiguousSkillSchema,
    ReviewAssistanceSchema,
)


def _make_gemini_response(
    text: (
        str | None
    ) = '{"selected_skill": "Apache Spark", "reason": "Big data context"}',
    finish_reason: str = "STOP",
    prompt_tokens: int = 12,
    candidates_tokens: int = 18,
    thoughts_tokens: int = 4,
    function_calls: list[MagicMock] | None = None,
) -> MagicMock:
    usage = MagicMock()
    usage.prompt_token_count = prompt_tokens
    usage.candidates_token_count = candidates_tokens
    usage.thoughts_token_count = thoughts_tokens
    usage.total_token_count = prompt_tokens + candidates_tokens + thoughts_tokens

    candidate = MagicMock()
    candidate.finish_reason = finish_reason

    resp = MagicMock()
    resp.text = text
    resp.candidates = [candidate]
    resp.usage_metadata = usage
    resp.function_calls = function_calls or []
    return resp


@pytest.mark.asyncio
async def test_gemini_provider_structured_success() -> None:
    provider = GeminiProvider(
        api_key="test-gemini-key", model=DEFAULT_GEMINI_MODEL, max_retries=1
    )
    mock_resp = _make_gemini_response()

    with patch.object(
        provider._client.aio.models,  # type: ignore[union-attr]
        "generate_content",
        new_callable=AsyncMock,
        return_value=mock_resp,
    ) as mock_gen:
        res = await provider.generate_structured(
            prompt="Resolve Spark",
            schema=AmbiguousSkillSchema,
            system_prompt="System instructions",
            prompt_version="test_v1",
        )

    assert isinstance(res, AmbiguousSkillSchema)
    assert res.selected_skill == "Apache Spark"
    assert res.reason == "Big data context"
    assert len(provider.audit_log) == 1
    audit = provider.audit_log[0]
    assert audit.status == "success"
    assert audit.provider == "gemini"
    assert audit.model_version == DEFAULT_GEMINI_MODEL
    assert audit.prompt_tokens == 12
    assert audit.completion_tokens == 18
    assert audit.thinking_tokens == 4
    assert audit.total_tokens == 34
    mock_gen.assert_awaited_once()


@pytest.mark.asyncio
async def test_gemini_provider_missing_api_key() -> None:
    with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
        provider = GeminiProvider(api_key="", max_retries=1)
        with pytest.raises(LLMConfigurationError, match="GEMINI_API_KEY"):
            await provider.generate_structured(
                prompt="Hello", schema=AmbiguousSkillSchema
            )


@pytest.mark.asyncio
async def test_gemini_provider_rate_limit_retry_and_exhaustion() -> None:
    provider = GeminiProvider(api_key="test-gemini-key", max_retries=3)
    rate_err = genai_errors.APIError(429, {"error": {"message": "Quota exceeded"}})

    with (
        patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep,
        patch.object(
            provider._client.aio.models,  # type: ignore[union-attr]
            "generate_content",
            new_callable=AsyncMock,
            side_effect=rate_err,
        ) as mock_gen,
    ):
        with pytest.raises(LLMRateLimitError, match="429"):
            await provider.generate_structured(
                prompt="Resolve", schema=AmbiguousSkillSchema
            )

    assert mock_gen.await_count == 3
    assert mock_sleep.await_count == 2
    assert len(provider.audit_log) == 3
    assert all(a.status == "failed" for a in provider.audit_log)


@pytest.mark.asyncio
async def test_gemini_provider_timeout_retry_and_exhaustion() -> None:
    provider = GeminiProvider(
        api_key="test-gemini-key", timeout_seconds=0.5, max_retries=2
    )

    with (
        patch("asyncio.sleep", new_callable=AsyncMock),
        patch.object(
            provider._client.aio.models,  # type: ignore[union-attr]
            "generate_content",
            new_callable=AsyncMock,
            side_effect=asyncio.TimeoutError("Timed out"),
        ),
    ):
        with pytest.raises(LLMTimeoutError, match="timed out"):
            await provider.generate_structured(
                prompt="Resolve", schema=AmbiguousSkillSchema
            )


@pytest.mark.asyncio
async def test_gemini_provider_safety_refusal_does_not_retry() -> None:
    provider = GeminiProvider(api_key="test-gemini-key", max_retries=3)
    safety_resp = _make_gemini_response(text="", finish_reason="SAFETY")

    with patch.object(
        provider._client.aio.models,  # type: ignore[union-attr]
        "generate_content",
        new_callable=AsyncMock,
        return_value=safety_resp,
    ) as mock_gen:
        with pytest.raises(LLMSafetyError, match="SAFETY"):
            await provider.generate_structured(
                prompt="Unsafe", schema=AmbiguousSkillSchema
            )

    assert mock_gen.await_count == 1


@pytest.mark.asyncio
async def test_gemini_provider_tool_calling() -> None:
    provider = GeminiProvider(api_key="test-gemini-key", max_retries=1)
    fn_call = MagicMock()
    fn_call.name = "lookup_taxonomy"
    fn_call.args = {"skill": "PySpark"}

    tool_resp = _make_gemini_response(text=None, function_calls=[fn_call])

    with patch.object(
        provider._client.aio.models,  # type: ignore[union-attr]
        "generate_content",
        new_callable=AsyncMock,
        return_value=tool_resp,
    ):
        res = await provider.generate_with_tools(
            prompt="Normalize PySpark",
            tools=[
                {
                    "name": "lookup_taxonomy",
                    "description": "Lookup ESCO skill",
                    "parameters": {
                        "type": "object",
                        "properties": {"skill": {"type": "string"}},
                        "required": ["skill"],
                    },
                }
            ],
        )

    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "lookup_taxonomy"
    assert res.tool_calls[0].arguments == {"skill": "PySpark"}


def test_response_parser_validation_and_edge_cases() -> None:
    # 1. Valid JSON
    ok = ResponseParser.parse_and_validate(
        '{"selected_skill": "Python", "reason": "Exact match"}',
        AmbiguousSkillSchema,
    )
    assert ok.selected_skill == "Python"

    # 2. Markdown-wrapped JSON
    md = ResponseParser.parse_and_validate(
        '```json\n{"selected_skill": "SQL", "reason": "DB"}\n```',
        AmbiguousSkillSchema,
    )
    assert md.selected_skill == "SQL"

    # 3. Empty response
    with pytest.raises(LLMValidationError, match="empty"):
        ResponseParser.parse_and_validate("", AmbiguousSkillSchema)

    # 4. Invalid JSON
    with pytest.raises(LLMValidationError, match="Invalid JSON"):
        ResponseParser.parse_and_validate("{bad json", AmbiguousSkillSchema)

    # 5. Truncated MAX_TOKENS
    with pytest.raises(LLMValidationError, match="MAX_TOKENS"):
        ResponseParser.parse_and_validate(
            '{"selected_skill": "Py',
            AmbiguousSkillSchema,
            finish_reason="MAX_TOKENS",
        )

    # 6. Missing required fields
    with pytest.raises(LLMValidationError, match="Schema validation failed"):
        ResponseParser.parse_and_validate(
            '{"selected_skill": "Python"}', AmbiguousSkillSchema
        )

    # 7. Incorrect field types
    with pytest.raises(LLMValidationError, match="Schema validation failed"):
        ResponseParser.parse_and_validate(
            '{"category": "AI", "confidence": "not-a-float"}',
            ReviewAssistanceSchema,
        )

    # 8. Out-of-bounds confidence
    with pytest.raises(LLMValidationError, match="out of bounds"):
        ResponseParser.parse_and_validate(
            '{"category": "AI", "confidence": 1.5}', ReviewAssistanceSchema
        )


def test_prompt_manager() -> None:
    pm = PromptManager()
    prompt = pm.build_review_assistance_prompt(
        skill="LangGraph",
        context="Build stateful workflows using LangGraph",
        review_reason="OUT_OF_TAXONOMY",
    )
    assert "LangGraph" in prompt
    assert "OUT_OF_TAXONOMY" in prompt


@pytest.mark.asyncio
async def test_llm_resolution_node_handles_ambiguous_and_oot() -> None:
    mock_provider = MagicMock()
    mock_provider.generate_structured = AsyncMock(
        side_effect=[
            ReviewAssistanceSchema(category="AI Orchestration", confidence=0.88),
            AmbiguousSkillSchema(
                selected_skill="Spring Framework", reason="Java backend context"
            ),
        ]
    )

    state = {
        "raw_document": "We build agents with LangGraph and backend APIs in Spring.",
        "review_result": {
            "flagged_skills": [
                {"raw_skill": "LangGraph", "reason": "OUT_OF_TAXONOMY"},
                {
                    "raw_skill": "Spring",
                    "normalized_skill": "Spring Framework",
                    "reason": "REVIEW_REQUIRED",
                },
            ]
        },
    }

    result = await llm_resolution_node(state, provider=mock_provider)  # type: ignore[arg-type]
    resolutions = result["llm_result"]["resolutions"]
    assert len(resolutions) == 2
    assert resolutions[0]["category"] == "AI Orchestration"
    assert resolutions[0]["suggested_confidence"] == 0.88
    assert resolutions[1]["recommended_match"] == "Spring Framework"
    assert "llm_resolution_duration_ms" in result["execution_metadata"]


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_GEMINI_SMOKE_TESTS", "").lower() != "true",
    reason="Real Gemini API smoke test requires RUN_GEMINI_SMOKE_TESTS=true and GEMINI_API_KEY.",
)
async def test_gemini_real_api_smoke() -> None:
    provider = GeminiProvider(model=DEFAULT_GEMINI_MODEL)
    res = await provider.generate_structured(
        prompt="Classify the skill 'LangGraph' in the context 'Build multi-agent AI workflows'.",
        schema=ReviewAssistanceSchema,
        prompt_version="smoke_v1",
    )
    assert isinstance(res, ReviewAssistanceSchema)
    assert res.category
    assert 0.0 <= res.confidence <= 1.0
