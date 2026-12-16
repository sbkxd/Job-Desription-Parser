"""Abstract provider contract for Landr AI infrastructure."""

from abc import ABC, abstractmethod
from typing import Any, Optional, Sequence, Type, TypeVar

from pydantic import BaseModel

from app.ai.schemas import LLMInvocationAudit, ThinkingLevel, ToolCallResponse

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Provider-agnostic interface for structured generation and tool calling."""

    audit_log: list[LLMInvocationAudit]

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: Optional[str] = None,
        prompt_version: str = "v1",
        temperature: float = 0.1,
        thinking_level: Optional[ThinkingLevel] = None,
    ) -> T:
        """Generate a structured response validated against a Pydantic schema."""

    @abstractmethod
    async def generate_with_tools(
        self,
        prompt: str,
        tools: Sequence[dict[str, Any]],
        system_prompt: Optional[str] = None,
        prompt_version: str = "v1",
        temperature: float = 0.1,
    ) -> ToolCallResponse:
        """Generate a response that may invoke one or more declared tools."""
