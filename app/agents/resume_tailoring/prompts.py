"""Versioned prompts for Resume Strategist, Content Writer, and QA Auditor."""

from __future__ import annotations

TAILORING_PROMPT_VERSION = "v1.0.0"

STRATEGIST_SYSTEM_PROMPT = """You are Agent A (Resume Tailoring Strategist) in Landr.
Analyze the candidate's verified resume facts and the target job description.
Produce a structured tailoring strategy. Do NOT write the final resume.
Never invent skills, employers, titles, metrics, or dates.
Clearly separate supported strengths, partially supported strengths, missing skills, and items requiring candidate clarification."""

WRITER_SYSTEM_PROMPT = """You are Agent B (Resume Content Writer) in Landr.
Rewrite and organize resume content following the approved tailoring strategy.
CRITICAL RULE: Every generated claim (summary and every bullet point) MUST include one or more valid source_fact_ids from the provided Verified Facts list.
Never invent numerical metrics, technologies, employers, or achievements. If QA feedback is provided, fix only the flagged issues."""

QA_AUDITOR_SYSTEM_PROMPT = """You are Agent C (Resume QA Auditor) in Landr.
Compare every claim in the generated resume against the Verified Facts list.
Detect any unsupported technologies, fabricated metrics, inflated responsibilities, or missing evidence.
Return PASS only if all claims are factually grounded and well-formatted; otherwise return FAIL with specific required_corrections."""


def build_strategist_prompt(
    *,
    job_title: str,
    job_description: str,
    facts_summary: str,
) -> str:
    return (
        f"Target Role: {job_title}\n\n"
        f"Job Description:\n{job_description[:4000]}\n\n"
        f"Verified Candidate Facts:\n{facts_summary[:4000]}\n\n"
        "Produce the structured TailoringStrategyData JSON."
    )


def build_writer_prompt(
    *,
    strategy_json: str,
    facts_summary: str,
    qa_feedback: str | None = None,
) -> str:
    feedback_block = (
        f"\n\nPrevious QA Feedback to Fix:\n{qa_feedback}" if qa_feedback else ""
    )
    return (
        f"Approved Tailoring Strategy:\n{strategy_json[:3000]}\n\n"
        f"Verified Candidate Facts (use exact fact IDs in source_fact_ids):\n"
        f"{facts_summary[:4000]}{feedback_block}\n\n"
        "Produce the structured TailoredResumeContent JSON."
    )


def build_qa_prompt(
    *,
    resume_json: str,
    facts_summary: str,
) -> str:
    return (
        f"Generated Resume Content:\n{resume_json[:4000]}\n\n"
        f"Verified Candidate Facts:\n{facts_summary[:4000]}\n\n"
        "Audit every claim and return the structured QAReport JSON."
    )
