"""Central typed tool registry with Pydantic validation, permissions, timeouts, and idempotency."""

import asyncio
import enum
import hashlib
import inspect
import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Type
from uuid import UUID

from pydantic import BaseModel, ValidationError

from app.logging.logger import get_logger
from app.orchestration.monitoring.monitor import AuditEventType, ExecutionMonitorService
from app.orchestration.state.landr_state import AgentName, ToolResultRecord

logger = get_logger(__name__)


class ToolCategory(str, enum.Enum):
    CANDIDATE_PROFILE = "candidate_profile"
    RESUME = "resume"
    JOB = "job"
    COMPATIBILITY = "compatibility"
    APPLICATION = "application"
    PRIORITISATION = "prioritisation"
    GENERATION_ARTIFACT = "generation_artifact"
    EXPORT = "export"
    INFRASTRUCTURE = "infrastructure"


class ToolPermissionError(PermissionError):
    """Raised when a caller lacks permissions to execute a tool."""


class ToolValidationError(ValueError):
    """Raised when tool input or output fails Pydantic validation."""


class ToolTimeoutError(TimeoutError):
    """Raised when a tool exceeds its configured execution timeout."""


ToolHandler = Callable[[BaseModel], Awaitable[BaseModel] | BaseModel]


@dataclass(frozen=True)
class ToolDefinition:
    """Metadata and execution contract for a registered Landr tool."""

    name: str
    description: str
    category: ToolCategory
    input_schema: Type[BaseModel]
    output_schema: Type[BaseModel]
    handler: ToolHandler
    required_permissions: Set[str] = field(default_factory=set)
    requires_approval: bool = False
    read_only: bool = True
    idempotent: bool = True
    timeout_seconds: float = 15.0


class CentralToolRegistry:
    """Central registry for validating, authorizing, and executing Landr tools."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}
        self._idempotency_cache: Dict[str, ToolResultRecord] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a tool definition; reject duplicate names."""
        if not tool.name or not tool.name.strip():
            raise ValueError("Tool name must not be empty.")
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool registration rejected: '{tool.name}'")
        if not (
            isinstance(tool.input_schema, type)
            and issubclass(tool.input_schema, BaseModel)
        ):
            raise TypeError("tool.input_schema must be a Pydantic BaseModel subclass.")
        if not (
            isinstance(tool.output_schema, type)
            and issubclass(tool.output_schema, BaseModel)
        ):
            raise TypeError("tool.output_schema must be a Pydantic BaseModel subclass.")

        self._tools[tool.name] = tool
        logger.info(
            "central_tool_registered",
            tool_name=tool.name,
            category=tool.category.value,
            read_only=tool.read_only,
        )

    def get_tool(self, name: str) -> Optional[ToolDefinition]:
        return self._tools.get(name)

    def list_tools(
        self,
        user_permissions: Optional[Set[str]] = None,
        category: Optional[ToolCategory] = None,
    ) -> List[ToolDefinition]:
        """Return registered tools filtered by permissions and optional category."""
        result: List[ToolDefinition] = []
        for tool in self._tools.values():
            if category is not None and tool.category != category:
                continue
            if user_permissions is not None and not tool.required_permissions.issubset(
                user_permissions
            ):
                continue
            result.append(tool)
        return result

    @staticmethod
    def _compute_idempotency_key(
        thread_id: Optional[str], tool_name: str, validated_input: BaseModel
    ) -> str:
        raw = json.dumps(
            {
                "thread_id": thread_id or "",
                "tool": tool_name,
                "args": validated_input.model_dump(mode="json"),
            },
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def execute(
        self,
        name: str,
        arguments: Dict[str, Any],
        user_permissions: Optional[Set[str]] = None,
        execution_id: Optional[UUID] = None,
        thread_id: Optional[str] = None,
        monitor: Optional[ExecutionMonitorService] = None,
        idempotency_key: Optional[str] = None,
    ) -> ToolResultRecord:
        """Validate, authorize, execute with timeout, and audit a registered tool."""
        tool = self.get_tool(name)
        if tool is None:
            raise KeyError(f"Tool '{name}' is not registered.")

        # 1. Permission check
        perms = user_permissions or set()
        if not tool.required_permissions.issubset(perms):
            missing = sorted(tool.required_permissions - perms)
            raise ToolPermissionError(
                f"Missing required permissions for tool '{name}': {missing}"
            )

        # 2. Input schema validation
        try:
            validated_input = tool.input_schema.model_validate(arguments)
        except ValidationError as exc:
            raise ToolValidationError(
                f"Invalid input for tool '{name}': {exc}"
            ) from exc

        # 3. Idempotency check
        idem_key = idempotency_key or self._compute_idempotency_key(
            thread_id, name, validated_input
        )
        if tool.idempotent and idem_key in self._idempotency_cache:
            cached = self._idempotency_cache[idem_key]
            logger.info("tool_idempotent_cache_hit", tool_name=name)
            return cached

        start = time.perf_counter()
        tool_exec_id = await self._record_start(
            monitor, execution_id, thread_id, tool, validated_input
        )

        try:
            call_result = tool.handler(validated_input)
            raw_output = (
                await asyncio.wait_for(call_result, timeout=tool.timeout_seconds)
                if inspect.isawaitable(call_result)
                else call_result
            )

            validated_output = (
                raw_output
                if isinstance(raw_output, tool.output_schema)
                else tool.output_schema.model_validate(raw_output)
            )

            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            out_dict = validated_output.model_dump(mode="json")
            await self._record_success(
                monitor,
                tool_exec_id,
                execution_id,
                thread_id,
                name,
                duration_ms,
                out_dict,
            )

            record = ToolResultRecord(
                tool_name=name,
                success=True,
                summary=out_dict,
                duration_ms=duration_ms,
            )
            if tool.idempotent:
                self._idempotency_cache[idem_key] = record
            return record

        except asyncio.TimeoutError as exc:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            err_msg = f"Tool '{name}' timed out after {tool.timeout_seconds}s"
            await self._record_failure(
                monitor,
                tool_exec_id,
                execution_id,
                thread_id,
                name,
                duration_ms,
                err_msg,
            )
            raise ToolTimeoutError(err_msg) from exc

        except ValidationError as exc:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            err_msg = f"Tool '{name}' produced invalid output: {exc}"
            await self._record_failure(
                monitor,
                tool_exec_id,
                execution_id,
                thread_id,
                name,
                duration_ms,
                err_msg,
            )
            raise ToolValidationError(err_msg) from exc

        except Exception as exc:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            err_msg = str(exc)
            await self._record_failure(
                monitor,
                tool_exec_id,
                execution_id,
                thread_id,
                name,
                duration_ms,
                err_msg,
            )
            raise

    @staticmethod
    async def _record_start(
        monitor: Optional[ExecutionMonitorService],
        execution_id: Optional[UUID],
        thread_id: Optional[str],
        tool: ToolDefinition,
        validated_input: BaseModel,
    ) -> Optional[UUID]:
        if monitor is None or execution_id is None or thread_id is None:
            return None
        await monitor.record_event(
            execution_id=execution_id,
            thread_id=thread_id,
            event_type=AuditEventType.TOOL_INVOKED,
            agent_name=AgentName.ORCHESTRATOR.value,
            description=f"Invoking registered tool '{tool.name}'",
            metadata={"tool_name": tool.name, "category": tool.category.value},
        )
        tool_exec = await monitor.record_tool_start(
            execution_id=execution_id,
            thread_id=thread_id,
            tool_name=tool.name,
            input_summary=validated_input.model_dump(mode="json"),
        )
        return tool_exec.id

    @staticmethod
    async def _record_success(
        monitor: Optional[ExecutionMonitorService],
        tool_exec_id: Optional[UUID],
        execution_id: Optional[UUID],
        thread_id: Optional[str],
        name: str,
        duration_ms: float,
        out_dict: Dict[str, Any],
    ) -> None:
        if monitor is None or tool_exec_id is None:
            return
        await monitor.record_tool_finish(
            tool_exec_id=tool_exec_id,
            status="completed",
            duration_ms=duration_ms,
            output_summary=out_dict,
        )
        if execution_id is not None and thread_id is not None:
            await monitor.record_event(
                execution_id=execution_id,
                thread_id=thread_id,
                event_type=AuditEventType.TOOL_COMPLETED,
                agent_name=AgentName.ORCHESTRATOR.value,
                description=f"Tool '{name}' completed in {duration_ms}ms",
                metadata={"tool_name": name, "duration_ms": duration_ms},
            )

    @staticmethod
    async def _record_failure(
        monitor: Optional[ExecutionMonitorService],
        tool_exec_id: Optional[UUID],
        execution_id: Optional[UUID],
        thread_id: Optional[str],
        name: str,
        duration_ms: float,
        err_msg: str,
    ) -> None:
        if monitor is not None and tool_exec_id is not None:
            await monitor.record_tool_finish(
                tool_exec_id=tool_exec_id,
                status="failed",
                duration_ms=duration_ms,
                error_summary=err_msg,
            )
            if execution_id is not None and thread_id is not None:
                await monitor.record_event(
                    execution_id=execution_id,
                    thread_id=thread_id,
                    event_type=AuditEventType.TOOL_FAILED,
                    agent_name=AgentName.ORCHESTRATOR.value,
                    description=f"Tool '{name}' failed: {err_msg}",
                    metadata={"tool_name": name, "duration_ms": duration_ms},
                )
