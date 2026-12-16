# Implementation Plan - CareerOS Multi-Agent Platform Migration

## Current Phase
- **Phase 2**: Build the Agent Infrastructure and Persistent Orchestration for Landr *(Complete)*

## Completed Phases
- **Phase 2**: Shared Agent Infrastructure (`LandrState`, `AsyncPostgresSaver`, `AgentExecution`/`AgentAuditEvent`/`HumanApproval`/`ToolExecution`, `CentralToolRegistry`, `ApprovalService`, `ExecutionMonitorService`, `LandrOrchestratorService`, authenticated `/api/v1/orchestration/*` API, and demo interrupt/resume workflow).
- **Phase 1**: Gemini Provider Migration (`app/ai/`, `google-genai==3.10.0`, `gemini-3.5-flash-lite`, migrated JD fallback, Resume extraction, and Recommendations; removed `mistralai`).
- **Legacy Phases 0 - 10**: JD Skill Extraction, ESCO Normalization, Review Queue, LangGraph JD Pipeline, Resume Intelligence, Compatibility Engine, and Mistral Recommendations.
- **CareerOS Phase 0**: Repository Baseline & Architecture Review — documented in [docs/CAREEROS_ARCHITECTURE_AND_MIGRATION_PLAN.md](docs/CAREEROS_ARCHITECTURE_AND_MIGRATION_PLAN.md) and [PROJECT_COMPLETE_BREAKDOWN.md](PROJECT_COMPLETE_BREAKDOWN.md).

## Remaining Phases
1. **Phase 3**: Job Application Manager (`job_applications`, `application_status_history`, Application Manager Agent)
2. **Phase 4**: Job Prioritisation (`prioritisation_evaluations`, Job Prioritisation Agent)
3. **Phase 5**: Resume Tailoring (`tailored_resume_versions`, `resume_artifacts`, Jinja2 + LaTeX compiler, `FactInvariantVerifier`, Tailoring Agent w/ HITL & QA reflection)
4. **Phase 6**: Resume Manager (version lineage, SHA-256 deduplication, semantic diffing, Resume Manager Agent)
5. **Phase 7**: Frontend Integration (real SSE streaming, HITL modals, Diff & PDF preview, Application & Prioritisation views)
6. **Phase 8**: Testing, Integration & Evaluation (`tests/integration/`, anti-fabrication & compile benchmarks, production Docker)

## Key Decisions
1. **Reasoning vs. Execution Split**: Existing JD LangGraph, Resume PDF parsing, ESCO normalization, Compatibility scoring, and LaTeX compilation remain deterministic/reusable tools rather than independent LLM agents.
2. **Database Reuse**: Existing `jobs`, `skills`, `job_skills`, `review_queue`, `processing_runs`, `pipeline_events`, and `audit_logs` are preserved; CareerOS adds only missing domain and agent-execution tables.
3. **Anti-Fabrication**: Every tailored bullet must cite immutable `fact_code`s from `parsed_resume_facts` and pass deterministic entity/date/skill subset verification before QA semantic review.

## Risks
- Un-fine-tuned `DebertaLoader` head in JD extraction (`app/extraction/models/deberta_loader.py`).
- Small local ESCO dataset (36 skills in `esco_skills.json`).
- Missing `google-genai`, `langgraph-checkpoint-postgres`, and LaTeX compiler (`tectonic`/`pdflatex`) in baseline environment.
- No authentication or file/URL sandboxing in current API.

## Next Phase Goals (Phase 3)
- Implement `job_applications` & `application_status_history` models and Alembic migration.
- Register deterministic application-lifecycle tools in `CentralToolRegistry`.
- Implement the **Job Application Manager Agent** on top of `LandrOrchestratorService` and `ApprovalService`.
