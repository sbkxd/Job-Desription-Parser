"""Pydantic schemas for Agentic Resume Tailoring, Evidence, QA, and PDF Validation."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FactCategory(str, Enum):
    EDUCATION = "education"
    EMPLOYMENT = "employment"
    SKILLS = "skills"
    PROJECTS = "projects"
    CERTIFICATIONS = "certifications"
    ACHIEVEMENTS = "achievements"
    RESPONSIBILITIES = "responsibilities"
    DATES = "dates"
    OTHER = "other"


class ResumeFactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: str
    source_resume_id: str
    original_text: str
    normalized_interpretation: str
    fact_category: str
    original_section: str
    confidence_score: float | None = None
    is_user_clarification: bool = False
    parent_fact_id: UUID | None = None
    created_at: datetime


class ClarificationCreateRequest(BaseModel):
    fact_category: FactCategory = FactCategory.OTHER
    original_section: str = Field(default="Clarifications", max_length=128)
    clarification_text: str = Field(..., min_length=2, max_length=2000)
    parent_fact_id: UUID | None = None


class TailoringStrategyData(BaseModel):
    target_role: str
    job_requirement_summary: str
    supported_strengths: list[str] = Field(default_factory=list)
    partially_supported_strengths: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    unsupported_requirements: list[str] = Field(default_factory=list)
    transferable_experience: list[str] = Field(default_factory=list)
    recommended_section_order: list[str] = Field(
        default_factory=lambda: [
            "Summary",
            "Skills",
            "Experience",
            "Projects",
            "Education",
        ]
    )
    recommended_bullet_modifications: list[str] = Field(default_factory=list)
    skills_to_emphasise: list[str] = Field(default_factory=list)
    skills_to_retain: list[str] = Field(default_factory=list)
    content_to_shorten_or_remove: list[str] = Field(default_factory=list)
    missing_info_requiring_clarification: list[str] = Field(default_factory=list)
    risks_and_limitations: list[str] = Field(default_factory=list)


class EvidenceClaim(BaseModel):
    claim_text: str = Field(..., min_length=1)
    source_fact_ids: list[str] = Field(default_factory=list)
    transformation: str = "Rewording supported information"
    section: str = "Experience"


class ExperienceEntry(BaseModel):
    company: str
    title: str
    dates: str
    location: str | None = None
    bullets: list[EvidenceClaim] = Field(default_factory=list)


class ProjectEntry(BaseModel):
    name: str
    technologies: list[str] = Field(default_factory=list)
    url: str | None = None
    bullets: list[EvidenceClaim] = Field(default_factory=list)


class EducationEntry(BaseModel):
    institution: str
    degree: str
    dates: str
    details: str | None = None


class TailoredResumeContent(BaseModel):
    candidate_name: str
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    summary: EvidenceClaim
    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)

    def all_claims(self) -> list[EvidenceClaim]:
        claims = [self.summary]
        for exp in self.experience:
            claims.extend(exp.bullets)
        for proj in self.projects:
            claims.extend(proj.bullets)
        return claims


class EvidenceValidationResult(BaseModel):
    passed: bool
    supported_claims: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class QAReport(BaseModel):
    status: str = Field(..., pattern="^(PASS|FAIL)$")
    supported_claims: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    modified_claims: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    factual_inconsistencies: list[str] = Field(default_factory=list)
    formatting_issues: list[str] = Field(default_factory=list)
    required_corrections: list[str] = Field(default_factory=list)


class PDFValidationReport(BaseModel):
    passed: bool
    page_count: int = 0
    extracted_char_count: int = 0
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class StartTailoringRequest(BaseModel):
    master_resume_id: str = Field(..., min_length=1, max_length=256)
    job_id: UUID | None = None
    job_title: str | None = None
    company_name: str | None = None
    job_description_text: str | None = None
    resume_text: str | None = None
    template_id: str = Field(default="ats_classic", max_length=64)


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    feedback: str | None = None


class TailoringSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: str
    master_resume_id: str
    job_id: UUID | None = None
    thread_id: str
    status: str
    current_stage: str
    strategy_approval_status: str
    final_approval_status: str
    created_at: datetime
    updated_at: datetime
    strategy: dict[str, Any] | None = None
    tailored_resume: dict[str, Any] | None = None
    qa_report: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
