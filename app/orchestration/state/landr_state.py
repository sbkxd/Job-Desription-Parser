"""Typed shared state, Pydantic contracts, and LangGraph reducers for Landr."""

import enum
from typing import Annotated, Any, Dict, List, Optional, TypedDict, cast

from pydantic import BaseModel, Field

SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "gemini_api_key",
        "password",
        "token",
        "secret",
        "authorization",
        "raw_text",
        "resume_text",
        "full_resume_text",
        "ssn",
        "phone",
        "email",
    }
)


def append_list(left: Optional[List[Any]], right: Optional[List[Any]]) -> List[Any]:
    """LangGraph reducer that appends items without overwriting prior entries."""
    return list(left or []) + list(right or [])


def merge_dict(
    left: Optional[Dict[str, Any]], right: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """LangGraph reducer that merges dictionary updates safely."""
    merged = dict(left or {})
    if right:
        merged.update(right)
    return merged


def redact_sensitive_data(payload: Any, max_str_len: int = 240) -> Any:
    """Recursively redact sensitive keys and truncate oversized text for safe logging."""
    if isinstance(payload, dict):
        sanitized: Dict[str, Any] = {}
        for key, value in payload.items():
            key_lower = str(key).lower()
            if any(s in key_lower for s in SENSITIVE_KEYS):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = redact_sensitive_data(value, max_str_len=max_str_len)
        return sanitized
    if isinstance(payload, list):
        return [
            redact_sensitive_data(item, max_str_len=max_str_len)
            for item in payload[:25]
        ]
    if isinstance(payload, str):
        if len(payload) > max_str_len:
            return f"{payload[:max_str_len]}... [truncated {len(payload) - max_str_len} chars]"
        return payload
    return payload


class ExecutionStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    WAITING_FOR_INPUT = "WAITING_FOR_INPUT"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TaskType(str, enum.Enum):
    GENERAL = "general"
    APPLICATION_MANAGEMENT = "application_management"
    JOB_PRIORITISATION = "job_prioritisation"
    RESUME_TAILORING = "resume_tailoring"
    RESUME_MANAGEMENT = "resume_management"
    INFRASTRUCTURE_DEMO = "infrastructure_demo"


class AgentName(str, enum.Enum):
    ORCHESTRATOR = "landr_orchestrator"
    JOB_APPLICATION_MANAGER = "job_application_manager"
    JOB_PRIORITISATION = "job_prioritisation"
    RESUME_TAILORING = "resume_tailoring"
    RESUME_MANAGER = "resume_manager"
    INFRA_DEMO = "infra_demo_worker"


class ApprovalType(str, enum.Enum):
    APPLICATION_STATUS_CHANGE = "APPLICATION_STATUS_CHANGE"
    RESUME_STRATEGY_APPROVAL = "RESUME_STRATEGY_APPROVAL"
    RESUME_CONTENT_APPROVAL = "RESUME_CONTENT_APPROVAL"
    MASTER_RESUME_REPLACEMENT = "MASTER_RESUME_REPLACEMENT"
    RESUME_VERSION_ARCHIVE = "RESUME_VERSION_ARCHIVE"
    EXTERNAL_ACTION_APPROVAL = "EXTERNAL_ACTION_APPROVAL"


class ApprovalStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class CandidateProfileRef(BaseModel):
    """Lightweight reference to a persistent candidate profile (no raw PII bloat)."""

    candidate_id: str
    target_roles: List[str] = Field(default_factory=list)
    preferences_summary: Dict[str, Any] = Field(default_factory=dict)


class MasterResumeRef(BaseModel):
    """Reference to an immutable master resume artifact in storage."""

    resume_id: str
    artifact_id: Optional[str] = None
    storage_uri: Optional[str] = None
    sha256_hash: Optional[str] = None
    fact_count: int = 0


class JobReference(BaseModel):
    """Reference to a persisted Job record."""

    job_id: str
    title: Optional[str] = None
    company: Optional[str] = None
    source_url: Optional[str] = None


class ToolResultRecord(BaseModel):
    """Safe, validated summary of a single tool invocation."""

    tool_name: str
    success: bool
    summary: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    duration_ms: float = 0.0


class AgentDecisionRecord(BaseModel):
    """Observable routing or action decision recorded during execution."""

    agent: str
    decision: str
    reason: str
    target_route: Optional[str] = None


class ClarificationRequest(BaseModel):
    """Structured request for missing user input."""

    question_id: str
    prompt: str
    required_fields: List[str] = Field(default_factory=list)
    resolved: bool = False


class ApprovalRequest(BaseModel):
    """Structured human-in-the-loop approval request payload."""

    approval_id: str
    approval_type: ApprovalType
    requested_action: str
    reason: str
    context_summary: Dict[str, Any] = Field(default_factory=dict)


class LandrState(TypedDict, total=False):
    """Central LangGraph shared state for Landr multi-agent orchestration."""

    # Identity & Execution Coordinates (Shared)
    thread_id: str
    run_id: str
    user_id: str
    candidate_id: Optional[str]
    user_request: str
    task_type: str
    current_agent: str
    execution_status: str

    # Domain References (Shared, artifact-referenced — no binary PDFs)
    candidate_profile: Optional[Dict[str, Any]]
    master_resume_reference: Optional[Dict[str, Any]]
    parsed_resume_facts: List[Dict[str, Any]]
    current_job_reference: Optional[Dict[str, Any]]
    job_description_data: Optional[Dict[str, Any]]
    compatibility_report: Optional[Dict[str, Any]]
    application_status: Optional[Dict[str, Any]]
    prioritisation_results: List[Dict[str, Any]]
    resume_versions: Annotated[Dict[str, Any], merge_dict]

    # Accumulated Execution & Control State (Reducers prevent overwrites)
    tool_results: Annotated[List[Dict[str, Any]], append_list]
    agent_decisions: Annotated[List[Dict[str, Any]], append_list]
    clarification_requests: Annotated[List[Dict[str, Any]], append_list]
    approval_request: Optional[Dict[str, Any]]
    approval_status: Optional[str]
    approval_comment: Optional[str]
    execution_metadata: Annotated[Dict[str, Any], merge_dict]
    errors: Annotated[List[str], append_list]
    final_result: Optional[Dict[str, Any]]


class LandrStateModel(BaseModel):
    """Pydantic validator for constructing, serializing, and restoring LandrState."""

    thread_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    user_id: str = Field(..., min_length=1)
    candidate_id: Optional[str] = None
    user_request: str = Field(..., min_length=1)
    task_type: TaskType = TaskType.GENERAL
    current_agent: str = AgentName.ORCHESTRATOR.value
    execution_status: ExecutionStatus = ExecutionStatus.PENDING

    candidate_profile: Optional[CandidateProfileRef] = None
    master_resume_reference: Optional[MasterResumeRef] = None
    parsed_resume_facts: List[Dict[str, Any]] = Field(default_factory=list)
    current_job_reference: Optional[JobReference] = None
    job_description_data: Optional[Dict[str, Any]] = None
    compatibility_report: Optional[Dict[str, Any]] = None
    application_status: Optional[Dict[str, Any]] = None
    prioritisation_results: List[Dict[str, Any]] = Field(default_factory=list)
    resume_versions: Dict[str, Any] = Field(default_factory=dict)

    tool_results: List[ToolResultRecord] = Field(default_factory=list)
    agent_decisions: List[AgentDecisionRecord] = Field(default_factory=list)
    clarification_requests: List[ClarificationRequest] = Field(default_factory=list)
    approval_request: Optional[ApprovalRequest] = None
    approval_status: Optional[ApprovalStatus] = None
    approval_comment: Optional[str] = None
    execution_metadata: Dict[str, Any] = Field(default_factory=dict)
    errors: List[str] = Field(default_factory=list)
    final_result: Optional[Dict[str, Any]] = None

    def to_graph_state(self) -> LandrState:
        """Serialize validated Pydantic model to a JSON-safe LandrState dict."""
        return cast(LandrState, self.model_dump(mode="json"))

    @classmethod
    def from_graph_state(cls, state: Dict[str, Any]) -> "LandrStateModel":
        """Restore and validate a LandrState dict back into LandrStateModel."""
        return cls.model_validate(state)
