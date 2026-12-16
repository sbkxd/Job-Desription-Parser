"""Response validation and adaptation for structured LLM outputs."""

import json
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.schemas import LLMSafetyError, LLMValidationError
from app.logging.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_SAFETY_FINISH_REASONS = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
}


class ResponseParser:
    """Validates raw LLM text and finish reasons against Pydantic schemas."""

    @staticmethod
    def check_finish_reason(finish_reason: Optional[str]) -> None:
        """Reject safety-blocked or truncated responses before JSON parsing."""
        if not finish_reason:
            return
        normalized = str(finish_reason).upper().split(".")[-1]
        if normalized in _SAFETY_FINISH_REASONS:
            raise LLMSafetyError(
                f"Model refused or blocked output (finish_reason={normalized})."
            )
        if normalized == "MAX_TOKENS":
            raise LLMValidationError(
                "Model output was truncated due to MAX_TOKENS limit."
            )

    @staticmethod
    def _extract_json_text(raw_response: str) -> str:
        """Strip markdown code fences and isolate JSON payload."""
        cleaned = raw_response.strip()
        if not cleaned:
            raise LLMValidationError("Model returned an empty response.")

        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()

        if not (cleaned.startswith("{") or cleaned.startswith("[")):
            start_idx = cleaned.find("{")
            end_idx = cleaned.rfind("}")
            if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                cleaned = cleaned[start_idx : end_idx + 1]

        return cleaned

    @classmethod
    def parse_and_validate(
        cls,
        raw_response: Optional[str],
        schema: Type[T],
        finish_reason: Optional[str] = None,
    ) -> T:
        """Parse raw JSON text and validate against a Pydantic v2 schema."""
        cls.check_finish_reason(finish_reason)

        if not raw_response or not raw_response.strip():
            raise LLMValidationError("Model returned an empty response.")

        cleaned = cls._extract_json_text(raw_response)

        try:
            parsed_json: Any = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.error(
                "llm_json_decode_failed",
                error=str(exc),
                raw_preview=raw_response[:200],
            )
            raise LLMValidationError(f"Invalid JSON format: {exc}") from exc

        try:
            validated = schema.model_validate(parsed_json)
            if hasattr(validated, "confidence"):
                conf = getattr(validated, "confidence")  # noqa: B009
                if not isinstance(conf, (int, float)) or not (
                    0.0 <= float(conf) <= 1.0
                ):
                    raise LLMValidationError(
                        f"Confidence score {conf} is out of bounds [0.0, 1.0]"
                    )
            return validated
        except LLMValidationError:
            raise
        except (ValidationError, ValueError) as exc:
            logger.error(
                "llm_schema_validation_failed",
                schema=schema.__name__,
                error=str(exc),
            )
            raise LLMValidationError(
                f"Schema validation failed for {schema.__name__}: {exc}"
            ) from exc
