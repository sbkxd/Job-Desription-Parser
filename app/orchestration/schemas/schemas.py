"""Pydantic schemas for Pipeline Orchestration (Milestone 7.1)."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class PipelineUrlRequest(BaseModel):
    """Payload for triggering the job description parser pipeline with a URL."""

    url: str = Field(..., description="The URL of the job description to fetch.")


class PipelinePdfRequest(BaseModel):
    """Payload for triggering the job description parser pipeline with a PDF path."""

    pdf_path: str = Field(..., description="The local path to a PDF job description.")


class PipelineStageResult(BaseModel):
    """Result of an individual execution stage of the pipeline."""

    stage: str
    status: str
    duration_ms: float
    data: Dict[str, Any] = Field(default_factory=dict)


class PipelineResult(BaseModel):
    """E2E result from a complete parser pipeline execution."""

    success: bool
    job_id: Optional[str] = None
    ingestion: Dict[str, Any] = Field(default_factory=dict)
    segmentation: Dict[str, Any] = Field(default_factory=dict)
    extraction: Dict[str, Any] = Field(default_factory=dict)
    normalization: Dict[str, Any] = Field(default_factory=dict)
    review: Dict[str, Any] = Field(default_factory=dict)
    llm: Dict[str, Any] = Field(default_factory=dict)
    errors: List[str] = Field(default_factory=list)
    execution_metadata: Dict[str, Any] = Field(default_factory=dict)


class AmbiguousSkillSchema(BaseModel):
    """Schema for resolving ambiguous taxonomy matches."""

    selected_skill: Optional[str] = Field(
        default=None,
        description="The selected canonical candidate match from the provided list, or null if none fit.",
    )
    reason: str = Field(
        description="Reasoning process for selecting or rejecting the candidates based on context."
    )


class ReviewAssistanceSchema(BaseModel):
    """Schema for out-of-taxonomy review support."""

    category: str = Field(
        description="The suggested category/grouping for this new out-of-taxonomy skill."
    )
    confidence: float = Field(
        description="Confidence score between 0.0 and 1.0 representing the quality of the classification."
    )


class LLMResolution(BaseModel):
    """Structuring the schema of LLM resolution outputs."""

    selected_skill: str
    reason: str
    confidence: float


class MCPResponse(BaseModel):
    """Response returned by Model Context Protocol tools execution."""

    tool: str
    success: bool
    output: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
