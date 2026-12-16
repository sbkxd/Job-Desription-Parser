"""Unit tests for Phase 4: Agentic Resume Tailoring, Evidence, LaTeX, and PDF Validation."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import fitz
import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agents.resume_tailoring.graph import (
    TailoringGraphState,
    build_resume_tailoring_graph,
)
from app.ai import LLMProvider
from app.models.models import ResumeFact
from app.tailoring.evidence import EvidenceValidationService
from app.tailoring.latex import (
    escape_latex,
    render_latex_resume,
    validate_safe_url,
)
from app.tailoring.pdf_validator import validate_pdf_bytes
from app.tailoring.schemas import (
    EvidenceClaim,
    ExperienceEntry,
    QAReport,
    TailoredResumeContent,
    TailoringStrategyData,
)


def _make_fact(
    *,
    user_id: str = "alice",
    resume_id: str = "master-1",
    text: str = "Built FastAPI microservices in Python",
    is_clarification: bool = False,
) -> ResumeFact:
    return ResumeFact(
        id=uuid4(),
        user_id=user_id,
        source_resume_id=resume_id,
        original_text=text,
        normalized_interpretation=text,
        fact_category="employment",
        original_section="Experience",
        is_user_clarification=is_clarification,
    )


def _make_resume_content(fact_id: str) -> TailoredResumeContent:
    return TailoredResumeContent(
        candidate_name="Alice Smith",
        email="alice@example.com",
        linkedin_url="https://linkedin.com/in/alice",
        summary=EvidenceClaim(
            claim_text="Backend engineer experienced in Python and FastAPI.",
            source_fact_ids=[fact_id],
            section="Summary",
        ),
        skills=["Python", "FastAPI"],
        experience=[
            ExperienceEntry(
                company="Acme Corp",
                title="Software Engineer",
                dates="2022 - Present",
                bullets=[
                    EvidenceClaim(
                        claim_text="Built FastAPI microservices in Python.",
                        source_fact_ids=[fact_id],
                        section="Experience",
                    )
                ],
            )
        ],
    )


# ---------------------------------------------------------------------------
# 1. Evidence & Provenance Tests
# ---------------------------------------------------------------------------


def test_evidence_validation_passes_for_owned_fact_and_clarification() -> None:
    fact = _make_fact(user_id="alice", resume_id="master-1")
    clarification = _make_fact(
        user_id="alice", resume_id="other", is_clarification=True
    )
    content = _make_resume_content(str(fact.id))
    content.experience[0].bullets.append(
        EvidenceClaim(
            claim_text="Clarified deployment experience.",
            source_fact_ids=[str(clarification.id)],
        )
    )

    res = EvidenceValidationService.validate(
        content,
        [fact, clarification],
        user_id="alice",
        master_resume_id="master-1",
    )
    assert res.passed is True
    assert len(res.supported_claims) == 3


def test_evidence_validation_rejects_unsupported_and_cross_user_facts() -> None:
    foreign_fact = _make_fact(user_id="bob", resume_id="master-1")
    content = _make_resume_content(str(foreign_fact.id))

    res = EvidenceValidationService.validate(
        content,
        [foreign_fact],
        user_id="alice",
        master_resume_id="master-1",
    )
    assert res.passed is False
    assert len(res.unsupported_claims) == 2

    # Missing source_fact_ids
    content_no_ids = _make_resume_content("")
    content_no_ids.summary.source_fact_ids = []
    res2 = EvidenceValidationService.validate(
        content_no_ids, [], user_id="alice", master_resume_id="master-1"
    )
    assert res2.passed is False


# ---------------------------------------------------------------------------
# 2. LaTeX Escaping & Rendering Tests
# ---------------------------------------------------------------------------


def test_latex_escaping_and_url_validation() -> None:
    escaped = escape_latex("100% & $50 #1_test {a} ~ ^ \\")
    assert r"\%" in escaped
    assert r"\&" in escaped
    assert r"\$" in escaped
    assert r"\#" in escaped
    assert r"\_" in escaped
    assert r"\textbackslash{}" in escaped

    assert validate_safe_url("https://github.com/alice") == "https://github.com/alice"
    assert validate_safe_url("javascript:alert(1)") is None

    fact_id = str(uuid4())
    tex = render_latex_resume(_make_resume_content(fact_id))
    assert r"\documentclass" in tex
    assert "Alice Smith" in tex
    assert "Built FastAPI microservices in Python." in tex


# ---------------------------------------------------------------------------
# 3. PyMuPDF PDF Validation Tests
# ---------------------------------------------------------------------------


def test_pdf_validation_with_pymupdf() -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Alice Smith\nBackend engineer experienced in Python.")
    valid_pdf = doc.tobytes()
    doc.close()

    res = validate_pdf_bytes(valid_pdf, _make_resume_content(str(uuid4())))
    assert res.passed is True
    assert res.page_count == 1

    # Blank PDF fails
    blank_doc = fitz.open()
    blank_doc.new_page()
    blank_pdf = blank_doc.tobytes()
    blank_doc.close()
    assert validate_pdf_bytes(blank_pdf).passed is False

    # Raw LaTeX marker in PDF fails
    bad_doc = fitz.open()
    bad_page = bad_doc.new_page()
    bad_page.insert_text((72, 72), r"\begin{itemize} leaked")
    bad_pdf = bad_doc.tobytes()
    bad_doc.close()
    assert validate_pdf_bytes(bad_pdf).passed is False


# ---------------------------------------------------------------------------
# 4. End-to-End LangGraph HITL & QA Loop Test (Mocked Gemini)
# ---------------------------------------------------------------------------


class MockTailoringLLM(LLMProvider):
    def __init__(self, fact_id: str) -> None:
        self.fact_id = fact_id
        self.qa_calls = 0

    async def generate_text(self, prompt: str, **kwargs: Any) -> str:
        return "mock"

    async def generate_with_tools(self, *args: Any, **kwargs: Any) -> Any:
        return None

    async def generate_structured(
        self, prompt: str, schema: type, **kwargs: Any
    ) -> Any:
        if schema is TailoringStrategyData:
            return TailoringStrategyData(
                target_role="Backend Engineer",
                job_requirement_summary="Python and FastAPI",
                supported_strengths=["FastAPI"],
            )
        if schema is TailoredResumeContent:
            return _make_resume_content(self.fact_id)
        if schema is QAReport:
            self.qa_calls += 1
            if self.qa_calls == 1:
                return QAReport(
                    status="FAIL",
                    required_corrections=["Tighten summary wording"],
                )
            return QAReport(
                status="PASS",
                supported_claims=["Built FastAPI microservices in Python."],
            )
        raise ValueError(f"Unexpected schema {schema}")


@pytest.mark.asyncio
async def test_tailoring_graph_hitl_and_qa_loop() -> None:
    fact = _make_fact()
    fact_id = str(fact.id)
    llm = MockTailoringLLM(fact_id)
    checkpointer = MemorySaver()
    graph = build_resume_tailoring_graph(llm_provider=llm, checkpointer=checkpointer)
    thread_id = f"tailor-test-{uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}

    initial = TailoringGraphState(
        session_id=uuid4(),
        user_id="alice",
        master_resume_id="master-1",
        job_title="Backend Engineer",
        job_description="Need Python and FastAPI",
        facts_summary=f"[{fact_id}] {fact.original_text}",
        facts_payload=[
            {
                "id": fact_id,
                "user_id": "alice",
                "source_resume_id": "master-1",
                "original_text": fact.original_text,
                "normalized_interpretation": fact.normalized_interpretation,
                "fact_category": "employment",
                "original_section": "Experience",
                "is_user_clarification": False,
            }
        ],
    )

    # 1. Start -> pauses at Approval A
    s1 = TailoringGraphState.model_validate(await graph.ainvoke(initial, config=config))
    assert s1.strategy is not None
    assert s1.status == "WAITING_STRATEGY_APPROVAL"

    # 2. Approve strategy -> Writer -> Evidence -> QA (FAIL -> retry -> PASS) -> Approval B
    s2 = TailoringGraphState.model_validate(
        await graph.ainvoke(Command(resume={"approved": True}), config=config)
    )
    assert s2.qa_report is not None
    assert s2.qa_report.status == "PASS"
    assert s2.qa_attempts == 2
    assert s2.evidence_result is not None
    assert s2.evidence_result.passed is True

    # 3. Approve final -> LaTeX rendered (compiler unavailable on Windows handled cleanly)
    s3 = TailoringGraphState.model_validate(
        await graph.ainvoke(Command(resume={"approved": True}), config=config)
    )
    assert s3.latex_source is not None
    assert "Alice Smith" in s3.latex_source
