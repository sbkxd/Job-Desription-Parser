"""Schemas and exception hierarchy for the central AI provider layer."""

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ThinkingLevel = Literal["minimal", "low", "medium", "high"]


class LLMProviderError(RuntimeError):
    """Base exception for all AI provider errors."""


class LLMConfigurationError(LLMProviderError):
    """Raised when required provider configuration (e.g. API key) is missing."""


class LLMRateLimitError(LLMProviderError):
    """Raised when the provider returns HTTP 429 / quota exhaustion."""


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM request exceeds the configured timeout."""


class LLMSafetyError(LLMProviderError):
    """Raised when the provider blocks or refuses generation due to safety/policy."""


class LLMValidationError(LLMProviderError):
    """Raised when model output is empty, truncated, invalid JSON, or fails schema validation."""


class LLMInvocationAudit(BaseModel):
    """Structured audit metrics for every LLM API invocation."""

    provider: str = "gemini"
    prompt_version: str
    model_version: str
    request_timestamp: str
    response_timestamp: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    thinking_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    status: str  # success | failed
    error_type: Optional[str] = None
    error_message: Optional[str] = None


class ToolCall(BaseModel):
    """Normalized representation of a function/tool call emitted by the LLM."""

    name: str = Field(..., description="Function/tool name.")
    arguments: dict[str, Any] = Field(
        default_factory=dict, description="Parsed JSON arguments for the tool."
    )


class ToolCallResponse(BaseModel):
    """Normalized response from a tool-calling LLM turn."""

    text: Optional[str] = Field(default=None, description="Textual response, if any.")
    tool_calls: list[ToolCall] = Field(
        default_factory=list, description="Requested function/tool calls."
    )
    finish_reason: Optional[str] = Field(default=None)
