# Tasks - CareerOS Multi-Agent Migration

## Pending
- [ ] Phase 3: Job Application Manager (`job_applications`, `application_status_history`, Application Manager Agent)
- [ ] Phase 4: Job Prioritisation (`prioritisation_evaluations`, Job Prioritisation Agent)
- [ ] Phase 5: Resume Tailoring (LaTeX templates, `tectonic`/`pdflatex`, `FactInvariantVerifier`, Tailoring Agent + QA reflection)
- [ ] Phase 6: Resume Manager (lineage governance, SHA-256 deduplication, version diffing)
- [ ] Phase 7: Frontend integration (real SSE, HITL modals, Diff/PDF studio, Application & Prioritisation UI)
- [ ] Phase 8: Testing & evaluation (`tests/integration/`, anti-fabrication & LaTeX benchmarks, Docker)

## In Progress
*None (Awaiting Phase 1 start)*

## Blocked
*None*

## Completed
- [x] Phase 2: Landr agent infrastructure & persistent orchestration (`LandrState`, `AsyncPostgresSaver`, 4 DB tables + migration `c2d3e4f5a6b7`, `CentralToolRegistry`, `ApprovalService`, `ExecutionMonitorService`, authenticated `/api/v1/orchestration/*`, demo interrupt/resume workflow)
- [x] Phase 1: Gemini provider migration (`app/ai/`, `google-genai==3.10.0`, `gemini-3.5-flash-lite`, migrated all LLM workflows, removed `mistralai`)
- [x] Phase 0: Complete repository inspection ([PROJECT_COMPLETE_BREAKDOWN.md](PROJECT_COMPLETE_BREAKDOWN.md))
- [x] Phase 0: CareerOS target architecture, ER diagram, agent matrix, and 8-phase migration plan ([docs/CAREEROS_ARCHITECTURE_AND_MIGRATION_PLAN.md](docs/CAREEROS_ARCHITECTURE_AND_MIGRATION_PLAN.md))
- [x] Legacy Phases 0 - 10: Baseline JD Skill Extraction, ESCO Normalization, Review Queue, LangGraph JD Pipeline, Resume Intelligence, Compatibility Engine, and Recommendations
