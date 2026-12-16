"""Harmless infrastructure demonstration tools registered in CentralToolRegistry."""

from pydantic import BaseModel, Field

from app.orchestration.tools.registry import (
    CentralToolRegistry,
    ToolCategory,
    ToolDefinition,
)


class DiagnosticEchoInput(BaseModel):
    objective: str = Field(..., min_length=1, description="User or test objective.")


class DiagnosticEchoOutput(BaseModel):
    normalized_objective: str
    word_count: int
    safe_for_demo: bool = True


class SampleReadinessInput(BaseModel):
    target_action: str = Field(..., min_length=1)


class SampleReadinessOutput(BaseModel):
    target_action: str
    precheck_passed: bool
    requires_human_approval: bool
    summary: str


def _handle_echo(payload: BaseModel) -> BaseModel:
    assert isinstance(payload, DiagnosticEchoInput)
    cleaned = " ".join(payload.objective.strip().split())
    return DiagnosticEchoOutput(
        normalized_objective=cleaned,
        word_count=len(cleaned.split()),
        safe_for_demo=True,
    )


def _handle_readiness_check(payload: BaseModel) -> BaseModel:
    assert isinstance(payload, SampleReadinessInput)
    return SampleReadinessOutput(
        target_action=payload.target_action,
        precheck_passed=True,
        requires_human_approval=True,
        summary=f"Controlled readiness precheck passed for '{payload.target_action}'.",
    )


def build_default_tool_registry() -> CentralToolRegistry:
    """Create a CentralToolRegistry pre-populated with safe infrastructure tools."""
    registry = CentralToolRegistry()
    registry.register(
        ToolDefinition(
            name="echo_diagnostic",
            description="Normalizes an objective string and verifies infrastructure telemetry.",
            category=ToolCategory.INFRASTRUCTURE,
            input_schema=DiagnosticEchoInput,
            output_schema=DiagnosticEchoOutput,
            handler=_handle_echo,
            required_permissions={"orchestration:run"},
            requires_approval=False,
            read_only=True,
            idempotent=True,
            timeout_seconds=5.0,
        )
    )
    registry.register(
        ToolDefinition(
            name="sample_readiness_check",
            description="Performs a harmless precheck before requesting human approval.",
            category=ToolCategory.INFRASTRUCTURE,
            input_schema=SampleReadinessInput,
            output_schema=SampleReadinessOutput,
            handler=_handle_readiness_check,
            required_permissions={"orchestration:run"},
            requires_approval=True,
            read_only=True,
            idempotent=True,
            timeout_seconds=5.0,
        )
    )
    return registry
