# Landr – Multi-Agent Job Search and Application Intelligence Platform

**Course:** Agentic AI & Autonomous Intelligence (Sai University)
**Repository:** https://github.com/sbkxd/Job-Desription-Parser

## Team Members
- **Member 1** (`[Name]`, `[Roll Number]`) – AI Orchestration and Agent Infrastructure (33.33%)
- **Member 2** (`[Name]`, `[Roll Number]`) – Job Intelligence and Application Management (33.33%)
- **Member 3** (`[Name]`, `[Roll Number]`) – Resume Intelligence and Tailoring (33.33%)

---

## 1. Abstract
Landr is a multi-agent career intelligence platform that unifies job description (JD) analysis, application lifecycle tracking, and evidence-backed resume tailoring into a single continuous workflow. Built with FastAPI, Next.js, Neon PostgreSQL, LangGraph, and Google Gemini, Landr enforces strict factual provenance so no fabricated skills or metrics can appear in tailored resumes.

## 2. Problem Statement & Motivation
Job seekers routinely juggle disconnected tools for parsing job descriptions, tracking applications, and tailoring resumes, while generic LLM rewriters frequently hallucinate unsupported skills or metrics. Landr solves this with a persistent, human-in-the-loop (HITL) multi-agent pipeline.

## 3. System Architecture & Continuous Workflow
1. **Upload & Document Processing**: Master Resume PDF parsed via PyMuPDF into immutable `ResumeFact` records.
2. **JD Intelligence & Compatibility**: Deterministic skill/keyword compatibility scoring and JD analysis.
3. **Application Context**: `intake_job_application()` with layered duplicate detection (`SAVED` -> user confirmation).
4. **Tailoring Strategy (Agent A)** + **Human Approval A** (`interrupt()`).
5. **Evidence-Backed Writer (Agent B)** -> **Deterministic `EvidenceValidationService`** -> **QA Auditor (Agent C)** with bounded correction loop.
6. **Human Final Approval B** (`interrupt()`) -> **Jinja2 LaTeX** -> **Tectonic PDF** -> **PyMuPDF Validation** -> **Authenticated Download**.

## 4. Database Design (Neon PostgreSQL + Alembic)
- **Phase 2**: `agent_executions`, `agent_audit_events`, `human_approvals`, `tool_executions`, plus LangGraph `checkpoints` tables.
- **Phase 3**: `job_applications`, `application_status_events` (immutable history).
- **Phase 4**: `resume_facts`, `tailoring_sessions`, `tailoring_strategies`, `tailored_resumes`, `resume_artifacts`.
- Latest Alembic head: `e4f5a6b7c8d9`.

## 5. Security
- Cryptographic JWT authentication (`PyJWT`) with `ALLOW_DEV_AUTH_BYPASS=false` in production.
- User ownership enforcement across all applications, tailoring sessions, and artifact downloads.
- Formula-injection sanitization (`=`, `+`, `-`, `@`, `\t`, `\r`) in CSV/XLSX exports.
- LaTeX special-character escaping and `-no-shell-escape` compiler isolation.

## 6. Verification & Evaluation Results
- **Unit Tests**: 24 passed (`test_application_manager.py`, `test_landr_infrastructure.py`, `test_resume_tailoring.py`).
- **Live Neon PostgreSQL Checkpointing**: `test_postgres_checkpointing.py` passed (1/1) across simulated process restart.
- **Frontend Production Build**: `npm run build` passed (0 TypeScript/Turbopack errors).
