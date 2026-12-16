"""Google Gemini AI provider implementation using the official google-genai SDK."""

import asyncio
import os
import random
import time
from datetime import datetime, timezone
from typing import Any, Optional, Sequence, Type, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from app.ai.base import LLMProvider
from app.ai.response_parser import ResponseParser
from app.ai.schemas import (
    LLMConfigurationError,
    LLMInvocationAudit,
    LLMProviderError,
    LLMRateLimitError,
    LLMSafetyError,
    LLMTimeoutError,
    LLMValidationError,
    ThinkingLevel,
    ToolCall,
    ToolCallResponse,
)
from app.logging.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def _mask_secret(secret: str) -> str:
    if not secret:
        return "NOT_SET"
    if len(secret) > 8:
        return f"{secret[:4]}...{secret[-4:]}"
    return "SET"


class GeminiProvider(LLMProvider):
    """Central Google Gemini provider supporting structured outputs, tools, retries, and auditing."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        default_thinking_level: Optional[ThinkingLevel] = "minimal",
    ) -> None:
        from app.config.settings import get_settings

        settings = get_settings()
        self.api_key = (
            api_key
            if api_key is not None
            else (settings.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", ""))
        )
        self.model = model or settings.GEMINI_MODEL or DEFAULT_GEMINI_MODEL
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.default_thinking_level = default_thinking_level
        self.audit_log: list[LLMInvocationAudit] = []

        if not self.api_key:
            logger.warning("gemini_api_key_missing")

        logger.info(
            "gemini_provider_initialized",
            model=self.model,
            api_key=_mask_secret(self.api_key),
            timeout_seconds=self.timeout_seconds,
        )

        self._client: Optional[genai.Client] = None
        if self.api_key:
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=int(self.timeout_seconds * 1000)
                ),
            )

    def _require_client(self) -> genai.Client:
        if not self.api_key:
            raise LLMConfigurationError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in environment or .env."
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=int(self.timeout_seconds * 1000)
                ),
            )
        return self._client

    @staticmethod
    def _extract_finish_reason(response: Any) -> Optional[str]:
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            fr = getattr(candidates[0], "finish_reason", None)
            return str(fr) if fr is not None else None
        return None

    @staticmethod
    def _extract_usage(response: Any) -> tuple[int, int, int, int]:
        usage = getattr(response, "usage_metadata", None)
        if not usage:
            return 0, 0, 0, 0
        prompt_t = int(getattr(usage, "prompt_token_count", 0) or 0)
        cand_t = int(getattr(usage, "candidates_token_count", 0) or 0)
        think_t = int(getattr(usage, "thoughts_token_count", 0) or 0)
        total_t = int(
            getattr(usage, "total_token_count", 0) or (prompt_t + cand_t + think_t)
        )
        return prompt_t, cand_t, think_t, total_t

    @staticmethod
    def _translate_exception(exc: Exception) -> tuple[LLMProviderError, bool]:
        """Map SDK/network exceptions to domain errors and indicate whether retryable."""
        if isinstance(exc, (LLMSafetyError, LLMConfigurationError)):
            return exc, False
        if isinstance(exc, LLMValidationError):
            return exc, True
        if isinstance(exc, asyncio.TimeoutError):
            return LLMTimeoutError(f"Gemini request timed out: {exc}"), True
        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            if code == 429:
                return (
                    LLMRateLimitError(f"Gemini rate limit exceeded (429): {exc}"),
                    True,
                )
            if code is not None and code >= 500:
                return LLMProviderError(f"Gemini server error ({code}): {exc}"), True
            return LLMProviderError(f"Gemini API error ({code}): {exc}"), False
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            return LLMTimeoutError(f"Gemini request timed out: {exc}"), True
        if "429" in msg or "rate limit" in msg or "resource exhausted" in msg:
            return LLMRateLimitError(f"Gemini rate limit exceeded: {exc}"), True
        return LLMProviderError(f"Gemini invocation error: {exc}"), True

    async def _call_with_retries(
        self,
        contents: Any,
        config: types.GenerateContentConfig,
        prompt_version: str,
        parser_fn: Any,
    ) -> Any:
        client = self._require_client()
        last_error: Optional[LLMProviderError] = None

        for attempt in range(self.max_retries):
            req_ts = datetime.now(timezone.utc).isoformat()
            start = time.perf_counter()

            logger.info(
                "gemini_call_started",
                model=self.model,
                prompt_version=prompt_version,
                attempt=attempt + 1,
                max_retries=self.max_retries,
            )

            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=self.model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self.timeout_seconds,
                )
                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                resp_ts = datetime.now(timezone.utc).isoformat()

                result = parser_fn(response)
                prompt_t, cand_t, think_t, total_t = self._extract_usage(response)

                self.audit_log.append(
                    LLMInvocationAudit(
                        provider="gemini",
                        prompt_version=prompt_version,
                        model_version=self.model,
                        request_timestamp=req_ts,
                        response_timestamp=resp_ts,
                        prompt_tokens=prompt_t,
                        completion_tokens=cand_t,
                        thinking_tokens=think_t,
                        total_tokens=total_t,
                        latency_ms=latency_ms,
                        status="success",
                    )
                )

                logger.info(
                    "gemini_call_succeeded",
                    model=self.model,
                    prompt_version=prompt_version,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_t,
                    completion_tokens=cand_t,
                    thinking_tokens=think_t,
                    total_tokens=total_t,
                )
                return result

            except Exception as exc:
                latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
                resp_ts = datetime.now(timezone.utc).isoformat()
                translated, retryable = self._translate_exception(exc)
                last_error = translated

                self.audit_log.append(
                    LLMInvocationAudit(
                        provider="gemini",
                        prompt_version=prompt_version,
                        model_version=self.model,
                        request_timestamp=req_ts,
                        response_timestamp=resp_ts,
                        latency_ms=latency_ms,
                        status="failed",
                        error_type=type(translated).__name__,
                        error_message=str(translated),
                    )
                )

                logger.warning(
                    "gemini_call_failed",
                    model=self.model,
                    prompt_version=prompt_version,
                    attempt=attempt + 1,
                    retryable=retryable,
                    latency_ms=latency_ms,
                    error=str(translated),
                )

                if not retryable or attempt >= self.max_retries - 1:
                    break

                backoff = (2.0**attempt) + random.uniform(0.0, 0.25)
                await asyncio.sleep(backoff)

        assert last_error is not None
        raise last_error

    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: Optional[str] = None,
        prompt_version: str = "v1",
        temperature: float = 0.1,
        thinking_level: Optional[ThinkingLevel] = None,
    ) -> T:
        """Call Gemini and return a Pydantic-validated structured output."""
        effective_thinking = thinking_level or self.default_thinking_level
        thinking_cfg = (
            types.ThinkingConfig(thinking_level=effective_thinking)  # type: ignore[arg-type]
            if effective_thinking
            else None
        )

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
            thinking_config=thinking_cfg,
        )

        def _parse(response: Any) -> T:
            finish_reason = self._extract_finish_reason(response)
            raw_text = getattr(response, "text", None)
            return ResponseParser.parse_and_validate(
                raw_text, schema, finish_reason=finish_reason
            )

        result: T = await self._call_with_retries(
            contents=prompt,
            config=config,
            prompt_version=prompt_version,
            parser_fn=_parse,
        )
        return result

    async def generate_with_tools(
        self,
        prompt: str,
        tools: Sequence[dict[str, Any]],
        system_prompt: Optional[str] = None,
        prompt_version: str = "v1",
        temperature: float = 0.1,
    ) -> ToolCallResponse:
        """Call Gemini with function declarations and return normalized tool calls."""
        declarations = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t.get("description", ""),
                parameters_json_schema=t.get("parameters"),
            )
            for t in tools
        ]
        tool_objs: Optional[list[Any]] = (
            [types.Tool(function_declarations=declarations)] if declarations else None
        )

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
            tools=tool_objs,
        )

        def _parse_tools(response: Any) -> ToolCallResponse:
            finish_reason = self._extract_finish_reason(response)
            ResponseParser.check_finish_reason(finish_reason)

            extracted_calls: list[ToolCall] = []
            raw_fn_calls = getattr(response, "function_calls", None) or []
            for fc in raw_fn_calls:
                name = getattr(fc, "name", "")
                args = getattr(fc, "args", None) or {}
                if name:
                    extracted_calls.append(ToolCall(name=name, arguments=dict(args)))

            return ToolCallResponse(
                text=getattr(response, "text", None),
                tool_calls=extracted_calls,
                finish_reason=finish_reason,
            )

        result: ToolCallResponse = await self._call_with_retries(
            contents=prompt,
            config=config,
            prompt_version=prompt_version,
            parser_fn=_parse_tools,
        )
        return result


def get_llm_provider(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    timeout_seconds: float = 30.0,
    max_retries: int = 3,
) -> LLMProvider:
    """Factory returning the configured central LLM provider (Gemini)."""
    return GeminiProvider(
        api_key=api_key,
        model=model,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
    )
