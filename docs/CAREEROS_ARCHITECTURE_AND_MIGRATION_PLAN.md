E# CareerOS — Phase 0 Architecture Proposal, Data Model & 8-Phase Migration Plan

**Target Platform:** CareerOS — Multi-Agent Career Intelligence and Job Application Management Platform
**Repository Baseline:** `D:\Altrosyn - JD Parser\JD Parser` (Git branch: `main`, HEAD: `4380b9b`, Reference Audit: [PROJECT_COMPLETE_BREAKDOWN.md](../PROJECT_COMPLETE_BREAKDOWN.md))
**Status:** Phase 0 Baseline & Architecture Design (No new agents implemented; no LLM provider migrated; working application logic untouched)

---

## Table of Contents

1. [Baseline Inspection Summary & Reusable Foundations](#1-baseline-inspection-summary--reusable-foundations)
2. [Target Architecture Proposal & Mermaid System Architecture](#2-target-architecture-proposal--mermaid-system-architecture)
3. [Architectural Boundaries & Proposed Module Structure](#3-architectural-boundaries--proposed-module-structure)
4. [Persistent Data Model & Proposed ER Diagram](#4-persistent-data-model--proposed-er-diagram)
5. [Agentic Behaviour Specification & Responsibility Matrix](#5-agentic-behaviour-specification--responsibility-matrix)
6. [Existing vs. New Functionality Table](#6-existing-vs-new-functionality-table)
7. [Risk Register](#7-risk-register)
8. [8-Phase Migration Strategy & Phase Dependency Map](#8-8-phase-migration-strategy--phase-dependency-map)
9. [Recommended First Implementation Steps (Phase 1 Entry Criteria)](#9-recommended-first-implementation-steps-phase-1-entry-criteria)

---

## 1. Baseline Inspection Summary & Reusable Foundations

Direct inspection of the codebase confirms the following baseline facts (verified against `app/`, `frontend/src/`, `alembic/`, and `pyproject.toml`):

### 1.1 Reusable Assets (Keep as Deterministic Services / Tools)
- **JD Ingestion & Preprocessing (`app/ingestion/`, `app/preprocessing/`):** `SourceDetector`, `RequestsFetcher`, `PlaywrightFetcher`, `TrafilaturaParser`, `TextCleaner`, `NoiseFilterService`, `BoilerplateDetector`, `SectionSegmenter`, `SectionClassifier`, and `SectionPurifier` are fully implemented and deterministic.
- **JD LangGraph Pipeline (`app/orchestration/graph/pipeline_graph.py`, `PipelineService`):** 8-node workflow (`fetch` → `segment` → `extract` → `normalize` → `review_eval` → optional `mistral_resolution` → `review_queue` → `persistence`) with PostgreSQL persistence (`jobs`, `skills`, `job_skills`, `review_queue`, `processing_runs`, `pipeline_events`).
- **ESCO Normalization (`app/normalization/`):** 4-stage cascade (`ExactMatcher` → `AliasMatcher` → `FuzzyMatcher` → `EmbeddingMatcher` using `all-MiniLM-L6-v2`) + `CandidateRanker`.
- **Resume Parsing & Compatibility (`app/resume/`, `app/compatibility/`):** `ResumeParser` (`pdfminer.six`), `ResumeExtractor` (structured schema output), and `CompatibilityEngine` (5-factor weighted deterministic scorer).
- **MCP Tool Abstractions (`app/orchestration/mcp/`):** `BaseMCPTool` and `MCPToolRegistry` provide typed Pydantic tool wrappers (`FetchJDTool`, `RunNERTool`, `LookupTaxonomyTool`, `SaveParsedJDTool`).
- **Infrastructure:** FastAPI `0.136.3`, SQLAlchemy `2.0.50` async (`asyncpg` + `psycopg`), Alembic `1.18.4`, `structlog` correlation-ID middleware, `PyMuPDF` (`1.27.2.3`), `Jinja2` (`3.1.6`), `sse-starlette` (`3.4.4`).

### 1.2 Broken, Incomplete, or Blocking Technical Debt
1. **LLM Provider Coupling:** `MistralClient` (`app/orchestration/mistral/mistral_client.py`) hardcodes `mistralai.client.Mistral` and `mistral-small-latest`, with in-memory-only `audit_log` lists. Three callers depend on it: `mistral_resolution_node`, `ResumeExtractor`, and `RecommendationService`.
2. **Database Persistence Gaps:** `ResumeService`, `CompatibilityService`, and `RecommendationService` are **stateless**—no candidate profiles, master resumes, parsed resume facts, applications, or tailored versions are stored in PostgreSQL. Furthermore, `ProcessingRun.job_id` and `AuditLog.job_id` in `app/models/models.py` are `nullable=False` foreign keys to `jobs.id`, preventing reuse for non-job agent runs (e.g., resume parsing or batch prioritisation) without schema generalization.
3. **Un-fine-tuned DeBERTa NER Head:** `DebertaLoader` (`app/extraction/models/deberta_loader.py`) loads `microsoft/deberta-v3-small` with a randomly initialized `AutoModelForTokenClassification` head, risking noisy skill extractions.
4. **Compatibility Substring Bug & Small Taxonomy:** `CompatibilityEngine._match_skills` uses bidirectional substring matching (`"go" in "mongodb"`), and `esco_skills.json` only has 36 skills (+ 2 custom).
5. **Missing Dependencies for Target Architecture:** `google-genai` (or `langchain-google-genai`), `langgraph-checkpoint-postgres`, `beautifulsoup4` (referenced in `TrafilaturaParser`), and a LaTeX compiler (`tectonic` or `pdflatex`) are **not installed** in `.venv` or on `PATH`.
6. **Frontend & Infra Gaps:** `InputSection.tsx` fakes pipeline progress with `setTimeout` timers; `ResultsDashboard.tsx` drops several backend fields and has no review/tailoring/application UI; `ApiService.checkHealth()` calls non-existent `/api/v1/health`; `Dockerfile` is a 7-line stub; `tests/integration/` does not exist; `black --check app/` fails on `app/ingestion/fetchers/playwright_fetcher.py`.

---

## 2. Target Architecture Proposal & Mermaid System Architecture

CareerOS elevates the platform from a stateless single-pass analyzer into a **stateful, multi-agent, persistent career management system** orchestrated by a central **CareerOS Orchestrator** built on LangGraph (`langgraph==1.2.4` + `PostgresSaver`).

### Core Architectural Principle: Reasoning vs. Execution Separation
- **Deterministic Services & Tools** perform all I/O, scraping, PDF text extraction, ESCO matching, weighted compatibility scoring, database CRUD, LaTeX escaping/rendering, PDF compilation, and entity/date invariant checks.
- **Four Specialised AI Agents** perform planning, strategy, content rewriting, triage reasoning, and semantic critique—never duplicating deterministic math or raw file parsing as separate LLM agents.

```mermaid
flowchart TB
    User(["User / Candidate Browser\n(Next.js 16 CareerOS Studio)"]) <-->|"REST + SSE Streaming + HITL Resume"| API["FastAPI Gateway\n(/api/v1/*)"]

    API --> Orch["CareerOS Orchestrator\n(Central LangGraph Supervisor / Router)"]
    Orch <-->|"Checkpoints & HITL interrupt()"| PG_Check[("PostgreSQL\nLangGraph PostgresSaver")]

    Orch -->|"Route: Application Lifecycle"| AppMgr["Agent 2: Job Application Manager\n(Stage transitions, follow-ups, readiness gates)"]
    Orch -->|"Route: Triage & Ranking"| Prio["Agent 3: Job Prioritisation Agent\n(ROI ranking, effort-vs-fit trade-offs)"]
    Orch -->|"Route: Tailoring Loop"| Tailor["Agent 1: Resume Tailoring Agent\n(Strategy -> LaTeX JSON -> Compile/QA Reflection)"]
    Orch -->|"Route: Versioning & Governance"| ResMgr["Agent 4: Resume Manager Agent\n(Master fact vault, version lineage, diffing)"]

    subgraph AIInfra["AI Provider Infrastructure (app/ai/)"]
        Gemini["GeminiClient\n(google-genai SDK, structured JSON, retries, DB audit)"]
    end

    AppMgr & Prio & Tailor & ResMgr --> Gemini

    subgraph Tools["Reusable Deterministic Services & Tools (app/tools/ + Existing)"]
        JDTool["JD Pipeline Tool\n(Existing workflow_graph)"]
        ResTool["Resume Parse Tool\n(pdfminer + Gemini + ESCO)"]
        CompTool["Compatibility Tool\n(Fixed CompatibilityEngine)"]
        TexTool["LaTeX Render & Compile Tool\n(Jinja2 + tectonic/pdflatex + PyMuPDF)"]
        FactTool["Fact Invariant Verifier\n(source_fact_ids + entity/date subset check)"]
        DBTools["Typed Repository Tools\n(Profiles, Apps, Versions, Artifacts)"]
    end

    AppMgr --> DBTools & JDTool
    Prio --> CompTool & DBTools
    Tailor --> ResTool & CompTool & TexTool & FactTool & DBTools
    ResMgr --> ResTool & DBTools

    DBTools --> PG[("PostgreSQL 15+\nCore + CareerOS Tables")]
    TexTool --> Store[("Artifact Storage\n(.tex, .pdf, master PDFs)")]
```

---

## 3. Architectural Boundaries & Proposed Module Structure

All new domain logic is cleanly separated from deterministic utilities and existing phase modules:

```text
app/
├── ai/                                  # [NEW - Phase 1] Provider-agnostic LLM abstraction
│   ├── base.py                          # Abstract LLMClient protocol (generate_structured, audit hook)
│   ├── gemini_client.py                 # Google Gemini SDK wrapper (retries, timeouts, token/latency tracking)
│   ├── mistral_legacy.py                # Optional temporary adapter during Phase 1 cutover
│   ├── response_parser.py               # Generalized JSON fence stripping & Pydantic validator
│   └── schemas.py                       # LLMInvocationRecord, ModelConfig, TokenUsage
│
├── agents/                              # [NEW - Phase 2+] Specialised CareerOS Agents
│   ├── base.py                          # BaseAgent contract & structured output helpers
│   ├── tailoring/                       # [Phase 5] Resume Tailoring Agent (Strategist, Writer, QA Critic)
│   ├── application_manager/             # [Phase 3] Job Application Manager Agent
│   ├── prioritisation/                  # [Phase 4] Job Prioritisation Agent
│   └── resume_manager/                  # [Phase 6] Resume Manager Agent
│
├── orchestration/                       # [EXTENDED - Phase 2+]
│   ├── careero_graph.py                 # Central CareerOS Orchestrator StateGraph (routes across 4 agents)
│   ├── state/
│   │   ├── state.py                     # Existing JD PipelineState (unchanged)
│   │   └── careero_state.py             # Shared CareerOSState + sub-graph states + reducers
│   ├── checkpointer.py                  # PostgreSQL PostgresSaver lifecycle & thread_id management
│   ├── tools/                           # Typed LangGraph/MCP tools wrapping deterministic services
│   │   ├── jd_tools.py                  # Wraps existing JD workflow_graph
│   │   ├── resume_tools.py              # Wraps ResumeService + fact_id extractor
│   │   ├── compatibility_tools.py       # Wraps CompatibilityEngine
│   │   ├── latex_tools.py               # Jinja2 escaping, tectonic/pdflatex compile, PyMuPDF inspect
│   │   ├── verification_tools.py        # Deterministic FactInvariantVerifier
│   │   └── db_tools.py                  # Read/write tools for profiles, applications, versions
│   ├── graph/pipeline_graph.py          # Existing JD LangGraph (kept reusable)
│   ├── nodes/                           # Existing JD nodes (mistral_resolution_node -> llm_resolution_node)
│   └── mcp/                             # Existing BaseMCPTool / MCPToolRegistry
│
├── profiles/                            # [NEW - Phase 2] Persistent Candidate Profiles
├── applications/                        # [NEW - Phase 3] Job Application Lifecycle & Status History
├── prioritisation/                      # [NEW - Phase 4] Deterministic pre-scoring + Prioritisation service
├── tailoring/                           # [NEW - Phase 5] LaTeX templates, escaper, compiler, QA invariants
├── artifacts/                           # [NEW - Phase 2/5] Local/S3-ready ArtifactStorage (.pdf, .tex, SHA-256)
├── resume/                              # [EXTENDED - Phase 2/6] MasterResume persistence, fact_id tagging, version lineage
├── compatibility/                       # [FIXED - Phase 2] Token-boundary + esco_id matching (no raw substrings)
├── ingestion/ preprocessing/ extraction/ normalization/ review/ presentation/  # [REUSED]
├── models/models.py                     # [EXTENDED] Reuses 7 tables + adds CareerOS tables
└── api/v1/endpoints/                    # [EXTENDED] /profiles, /applications, /prioritise, /tailor, /resumes, /stream
```

Frontend additions (`frontend/src/`):
- `app/applications/`, `app/tailor/`, `app/resumes/`, `app/prioritise/` (or unified multi-view CareerOS workspace with real Next.js routes).
- `components/agents/`: `OrchestratorStreamPanel.tsx` (real SSE), `HitlApprovalModal.tsx`, `TailoringDiffViewer.tsx`, `LatexPdfPreview.tsx`, `ApplicationBoard.tsx`, `PrioritisationMatrix.tsx`, `ResumeVersionTree.tsx`.

---

## 4. Persistent Data Model & Proposed ER Diagram

### 4.1 Reuse vs. New Entities Decision
- **Reused Existing Tables (`app/models/models.py`):** `jobs`, `skills`, `job_skills`, `review_queue`, `processing_runs`, `pipeline_events`, `audit_logs`.
- **Important Schema Constraint Identified in Baseline:** `ProcessingRun.job_id` and `AuditLog.job_id` are currently `NOT NULL` foreign keys to `jobs.id`. Rather than creating duplicate job tables or forcing dummy `Job` rows for resume-only operations, CareerOS introduces dedicated **`agent_executions`** and **`agent_audit_events`** tables (linking optionally to `job_id`, `candidate_id`, `application_id`, `thread_id`, plus LLM token/model metrics) while keeping `processing_runs` / `pipeline_events` / `audit_logs` intact for the JD pipeline and review queue.

```mermaid
erDiagram
    CANDIDATE_PROFILES ||--o{ MASTER_RESUMES : "owns"
    CANDIDATE_PROFILES ||--o{ JOB_APPLICATIONS : "submits"
    CANDIDATE_PROFILES ||--o{ PRIORITISATION_EVALUATIONS : "evaluated_for"
    CANDIDATE_PROFILES ||--o{ AGENT_EXECUTIONS : "initiates"

    MASTER_RESUMES ||--o{ PARSED_RESUME_FACTS : "contains_immutable"
    MASTER_RESUMES ||--o{ TAILORED_RESUME_VERSIONS : "derives"
    MASTER_RESUMES ||--o| RESUME_ARTIFACTS : "original_pdf"

    JOBS ||--o{ JOB_SKILLS : "requires"
    SKILLS ||--o{ JOB_SKILLS : "normalized_to"
    JOBS ||--o| REVIEW_QUEUE : "flagged_in"
    JOBS ||--o{ PROCESSING_RUNS : "jd_runs"
    PROCESSING_RUNS ||--o{ PIPELINE_EVENTS : "logs"
    JOBS ||--o{ AUDIT_LOGS : "jd_audit"
    JOBS ||--o{ JOB_APPLICATIONS : "targets"
    JOBS ||--o{ PRIORITISATION_EVALUATIONS : "ranked_in"
    JOBS ||--o{ TAILORED_RESUME_VERSIONS : "tailored_for"

    JOB_APPLICATIONS ||--o{ APPLICATION_STATUS_HISTORY : "tracks"
    JOB_APPLICATIONS ||--o| TAILORED_RESUME_VERSIONS : "uses_version"
    JOB_APPLICATIONS ||--o| PRIORITISATION_EVALUATIONS : "informed_by"

    TAILORED_RESUME_VERSIONS ||--o{ RESUME_ARTIFACTS : "generates_tex_pdf"
    TAILORED_RESUME_VERSIONS ||--o| TAILORED_RESUME_VERSIONS : "parent_version"

    AGENT_EXECUTIONS ||--o{ AGENT_AUDIT_EVENTS : "records"

    CANDIDATE_PROFILES {
        UUID id PK
        string full_name
        string email UK
        jsonb target_roles
        jsonb preferences
        datetime created_at
    }
    MASTER_RESUMES {
        UUID id PK
        UUID candidate_id FK
        string title
        string sha256_hash
        text raw_text
        jsonb structured_report
        bool is_active
        datetime created_at
    }
    PARSED_RESUME_FACTS {
        UUID id PK
        UUID master_resume_id FK
        string fact_code UK "e.g. exp_1_b2"
        string section_type
        text verbatim_text
        jsonb metadata_json
    }
    JOB_APPLICATIONS {
        UUID id PK
        UUID candidate_id FK
        UUID job_id FK
        UUID tailored_version_id FK
        string current_status "saved|tailoring|ready|applied|interview|offer|rejected"
        date applied_at
        date follow_up_due_at
        text notes
    }
    APPLICATION_STATUS_HISTORY {
        UUID id PK
        UUID application_id FK
        string from_status
        string to_status
        string actor "user|agent_app_manager"
        text reason
        datetime changed_at
    }
    PRIORITISATION_EVALUATIONS {
        UUID id PK
        UUID candidate_id FK
        UUID job_id FK
        int compatibility_score
        float priority_score
        string tier "apply_now|tailor_first|stretch|skip"
        jsonb rationale_json
        datetime evaluated_at
    }
    TAILORED_RESUME_VERSIONS {
        UUID id PK
        UUID master_resume_id FK
        UUID job_id FK
        UUID parent_version_id FK
        int version_number
        jsonb strategy_json
        jsonb tailored_content_json
        jsonb qa_report_json
        string status "draft|qa_passed|approved|archived"
        datetime created_at
    }
    RESUME_ARTIFACTS {
        UUID id PK
        UUID master_resume_id FK
        UUID tailored_version_id FK
        string artifact_type "original_pdf|latex_source|compiled_pdf"
        string storage_path
        string sha256_hash
        int page_count
        int byte_size
        datetime created_at
    }
    AGENT_EXECUTIONS {
        UUID id PK
        string thread_id
        string agent_name
        UUID candidate_id FK
        UUID job_id FK
        UUID application_id FK
        string status "running|waiting_hitl|completed|failed"
        int total_tokens
        float duration_ms
        datetime started_at
        datetime completed_at
    }
    AGENT_AUDIT_EVENTS {
        UUID id PK
        UUID execution_id FK
        string node_name
        string event_type "tool_call|llm_call|hitl_pause|qa_fail|error"
        jsonb payload_json
        datetime timestamp
    }
```

---

## 5. Agentic Behaviour Specification & Responsibility Matrix

| Dimension | 1. Resume Tailoring Agent | 2. Job Application Manager Agent | 3. Job Prioritisation Agent | 4. Resume Manager Agent |
| :--- | :--- | :--- | :--- | :--- |
| **Goal** | Produce a 1-page, ATS-optimized, factually grounded LaTeX + PDF resume tailored to a target `Job`. | Manage application lifecycle states, enforce readiness gates, and schedule follow-ups. | Rank saved/ingested `Job`s for a candidate by fit, gap closability, and application ROI. | Maintain immutable master resume facts, govern version lineage, diff versions, and prevent drift/duplication. |
| **Inputs** | `master_resume_id`, `parsed_resume_facts`, `job_id`, `JobIntelligenceReport`, `CompatibilityReport`. | `candidate_id`, `job_id` or `application_id`, user intent/action, tailored version status. | `candidate_id`, list of `job_id`s, candidate preferences (`target_roles`, seniority, remote). | `master_resume_id`, `tailored_version_id`s, new upload PDF, or archive/rollback command. |
| **Outputs** | `TailoringPlan`, `TailoredResumePayload` (w/ `fact_code`s), `.tex`, compiled `.pdf`, `QAAuditReport`. | Updated `JobApplication`, `ApplicationStatusHistory` entry, action checklist / reminders. | Ranked `PrioritisationEvaluation` list (`apply_now`, `tailor_first`, `stretch`, `skip`) + rationale. | Version tree, side-by-side semantic diff, active master selection, integrity report. |
| **Tools** | `parse_resume_tool`, `compute_compatibility_tool`, `render_latex_tool`, `compile_latex_tool`, `inspect_pdf_tool`, `fact_invariant_verifier`. | `run_jd_pipeline_tool`, `get_application_tool`, `transition_status_tool`, `check_tailoring_readiness_tool`. | `batch_compatibility_tool`, `get_candidate_prefs_tool`, `save_prioritisation_tool`. | `ingest_master_resume_tool`, `diff_versions_tool`, `archive_version_tool`, `verify_fact_lineage_tool`. |
| **Permissions** | Read-only on `MASTER_RESUMES` & `PARSED_RESUME_FACTS`; write drafts to `TAILORED_RESUME_VERSIONS` & `RESUME_ARTIFACTS`. | Read `JOBS` & `TAILORED_RESUME_VERSIONS`; read/write `JOB_APPLICATIONS` & `APPLICATION_STATUS_HISTORY`. | Read-only on `JOBS`, `CANDIDATE_PROFILES`, `MASTER_RESUMES`; write `PRIORITISATION_EVALUATIONS`. | Read/write `MASTER_RESUMES` (create-only, immutable), `PARSED_RESUME_FACTS`, `TAILORED_RESUME_VERSIONS.status`. |
| **Decision-Making (Autonomous vs Deterministic)** | **Autonomous:** Strategist chooses emphasis/order; Writer rephrases bullets; QA Critic judges semantic inflation.<br>**Deterministic:** Escaping, compiling, entity/date subset verification, page count. | **Autonomous:** Evaluates readiness, recommends next actions, drafts follow-up checklists.<br>**Deterministic:** State-machine transition validation (`saved -> applied` requires valid job/resume). | **Autonomous:** Synthesizes trade-offs (e.g., high skill match vs seniority stretch) into tier + rationale.<br>**Deterministic:** `CompatibilityEngine` base scoring & weighted sorting. | **Autonomous:** Summarizes meaningful changes across versions and recommends which version fits a new role.<br>**Deterministic:** SHA-256 deduplication, structural JSON diffing, archival rules. |
| **Shared State** | `TailoringState` (sub-graph of `CareerOSState`): `strategy`, `clarifications`, `latex_source`, `compile_errors`, `qa_report`, `revision_count`. | `ApplicationState`: `application_id`, `current_status`, `blockers`, `next_actions`. | `PrioritisationState`: `candidate_jobs`, `compat_matrix`, `ranked_evaluations`. | `ResumeManagerState`: `master_id`, `versions`, `diff_summary`, `integrity_ok`. |
| **Memory** | Short-term: `PostgresSaver` checkpoint across HITL.<br>Long-term: `PARSED_RESUME_FACTS` + `TAILORED_RESUME_VERSIONS`. | Long-term: `JOB_APPLICATIONS` + `APPLICATION_STATUS_HISTORY`. | Long-term: `CANDIDATE_PROFILES.preferences` + historical `PRIORITISATION_EVALUATIONS`. | Long-term: Immutable `MASTER_RESUMES` + `parent_version_id` lineage DAG. |
| **Conditional Routing** | Compile error → Writer (`revisions < 3`); Fact/QA fail → Writer (`revisions < 3`); `PASS` → HITL #2. | Missing JD/Resume → trigger ingestion; Unapproved draft → route to Tailoring Agent; Stale >7d → flag follow-up. | `tier == apply_now` → suggest Application Manager; `tier == tailor_first` → suggest Tailoring Agent. | Duplicate SHA-256 → reuse existing master; Fact mismatch → block promotion. |
| **Human Approval (HITL)** | **Required (2 gates):** (1) Pre-write strategy & gap-clarification `interrupt()`; (2) Post-QA diff & PDF approval `interrupt()`. | **Required:** Submitting/marking an external application as `applied` or deleting an application. | **Advisory:** User confirms batch shortlist before triggering tailoring runs. | **Required:** Promoting/replacing active `MasterResume` or purging archived versions. |
| **Error Recovery** | Gemini JSON repair; LaTeX compile log fed back to Writer; bounded `max_revisions=3` circuit breaker. | Invalid state transition rejected cleanly with actionable blocker list; idempotent status updates. | Partial batch failures skip failed JD and report per-job error without aborting batch. | Transactional DB rollback on failed ingestion; artifact writes occur before DB commit or clean up on fail. |
| **Verification** | `FactInvariantVerifier` (0 invented entities/dates/skills) + `PyMuPDF` page count + QA Critic `PASS`. | Validated state-transition table + audit row in `APPLICATION_STATUS_HISTORY`. | Deterministic score bounds `[0, 100]` + non-empty rationale tied to `CompatibilityReport`. | SHA-256 hash verification + `fact_code` foreign-key/lineage integrity check. |

---

## 6. Existing vs. New Functionality Table

| Capability | Current Baseline (`JD Parser`) | Target CareerOS Architecture | Migration Action |
| :--- | :--- | :--- | :--- |
| **LLM Provider** | `MistralClient` (`mistral-small-latest`) | `GeminiClient` (`google-genai`) behind `app/ai/base.py` | **Migrate (Phase 1)** |
| **JD Parsing Workflow** | 8-node LangGraph `workflow_graph` | Reusable `run_jd_pipeline_tool` invoked by Orchestrator / App Manager | **Reuse + swap LLM node (Phase 1–2)** |
| **Resume Parsing** | Stateless `pdfminer` + Mistral + ESCO | Persistent `MasterResume` + `ParsedResumeFacts` (`fact_code`s) | **Extend + Persist (Phase 2)** |
| **Compatibility Scoring** | Substring matching + 36 ESCO skills | `esco_id` + word-boundary matching + expanded taxonomy | **Fix & Reuse (Phase 2)** |
| **Resume Recommendations** | Single-shot advisory JSON only | Replaced/upgraded by Agentic **Resume Tailoring Agent** (LaTeX + PDF) | **Upgrade (Phase 5)** |
| **Application Tracking** | None | `JobApplication`, `ApplicationStatusHistory`, **Application Manager Agent** | **Build New (Phase 3)** |
| **Job Prioritisation** | None | `PrioritisationEvaluation`, **Job Prioritisation Agent** | **Build New (Phase 4)** |
| **Resume Version Management** | None (`localStorage` summary only) | `TailoredResumeVersion`, `ResumeArtifact`, **Resume Manager Agent** | **Build New (Phase 6)** |
| **Orchestration & Checkpointing** | JD-only `StateGraph`, no checkpointer | Central **CareerOS Orchestrator** + `PostgresSaver` HITL interrupts | **Build New (Phase 2)** |
| **Frontend UI** | Single-page 3-step wizard w/ timer progress | Multi-view CareerOS Studio, real SSE streaming, HITL modals, Diff/PDF viewer | **Upgrade (Phase 7)** |

---

## 7. Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- | :--- |
| **R1** | **LLM Fact Fabrication / Skill Inflation** during tailoring | High | Critical | `fact_code` provenance on every bullet, deterministic `FactInvariantVerifier` (entities/dates/skills subset check), QA Critic agent, and HITL #2 diff sign-off. |
| **R2** | **LaTeX Compilation Failures** on special characters or long bullets | High | High | Template-first Jinja2 rendering (LLM outputs JSON only), deterministic LaTeX escaper, `-no-shell-escape` sandbox, and compiler-error reflection loop. |
| **R3** | **Un-fine-tuned DeBERTa NER Noise** corrupting JD skills | High | Medium | Gate or disable `DebertaLoader` random head in Phase 2 until a fine-tuned skill-NER checkpoint is available; rely on expanded gazetteer + ESCO. |
| **R4** | **Gemini Structured Output Schema Drift** during migration | Medium | High | Strict Pydantic `response_schema` via `google-genai`, `ResponseParser` fallback, and schema-repair retry loop in Phase 1. |
| **R5** | **Scope Creep / Over-Agentification** slowing execution | Medium | Medium | Enforce strict boundary: extraction, ESCO matching, scoring, DB CRUD, and LaTeX compilation stay deterministic Python tools. |
| **R6** | **Windows / Docker TeX Dependency Drift** (`tectonic`/`pdflatex` missing locally) | Medium | Medium | Abstract `LaTeXCompilerTool` behind a clean interface; package `tectonic` in Docker worker image and document local install. |
| **R7** | **Zero Auth & Arbitrary File/URL Access** (SSRF / path traversal) | High | High | Harden `/run/pdf` and URL fetchers and add session/user scoping in Phase 2 alongside `CandidateProfile`. |

---

## 8. 8-Phase Migration Strategy & Phase Dependency Map

### 8.1 Phase Dependency Map

```mermaid
flowchart LR
    P0["Phase 0\nBaseline & Architecture\n(Current)"] --> P1["Phase 1\nGemini Provider Migration"]
    P1 --> P2["Phase 2\nShared Agent Infra &\nDB Persistence"]
    P2 --> P3["Phase 3\nJob Application Manager"]
    P2 --> P4["Phase 4\nJob Prioritisation"]
    P2 --> P5["Phase 5\nResume Tailoring\n(LaTeX + PDF + QA)"]
    P3 --> P4
    P5 --> P6["Phase 6\nResume Manager\n(Lineage & Diffing)"]
    P3 & P4 & P5 & P6 --> P7["Phase 7\nFrontend Integration\n(SSE, HITL, Studio)"]
    P7 --> P8["Phase 8\nTesting, Integration &\nAgent Evaluation"]
```

### 8.2 Phased Implementation Roadmap

1. **Phase 1: Gemini Provider Migration**
   - *Scope:* Create `app/ai/` (`LLMClient` interface, `GeminiClient` using `google-genai`, `ResponseParser`). Migrate `mistral_resolution_node` (rename/alias cleanly), `ResumeExtractor`, and `RecommendationService` to `GeminiClient`. Update `Settings` (`GEMINI_API_KEY`, `GEMINI_MODEL`).
   - *Exit Criteria:* Zero runtime calls to `MistralClient`; all existing unit tests pass with mocked `GeminiClient`; `ruff`, `black`, `mypy` clean.
2. **Phase 2: Shared Agent Infrastructure & Persistence**
   - *Scope:* Add `PostgresSaver` checkpointer (`langgraph-checkpoint-postgres`), `CareerOSState`, central `CareerOS Orchestrator` skeleton, `app/orchestration/tools/` wrappers, `ArtifactStorage`, and Alembic migrations for `candidate_profiles`, `master_resumes`, `parsed_resume_facts`, `agent_executions`, `agent_audit_events`. Fix `CompatibilityEngine` substring matching and gate un-fine-tuned `DebertaLoader`.
   - *Exit Criteria:* Master resumes persist with immutable `fact_code`s; `CareerOS` orchestrator checkpoints and resumes in PostgreSQL.
3. **Phase 3: Job Application Manager** *(depends on Phase 2)*
   - *Scope:* Implement `job_applications` & `application_status_history` models/migrations, `ApplicationService`, and **Job Application Manager Agent** with readiness-gate validation and HITL confirmation for external submission state transitions.
4. **Phase 4: Job Prioritisation** *(depends on Phase 2 & 3)*
   - *Scope:* Implement `prioritisation_evaluations` model/migration, deterministic batch compatibility scoring, and **Job Prioritisation Agent** producing tiered rankings (`apply_now`, `tailor_first`, `stretch`, `skip`) and routing recommendations.
5. **Phase 5: Resume Tailoring** *(depends on Phase 2)*
   - *Scope:* Implement `tailored_resume_versions` & `resume_artifacts` migrations, Jinja2 LaTeX templates, `LaTeXCompilerTool` (`tectonic`/`pdflatex` + `PyMuPDF`), deterministic `FactInvariantVerifier`, and **Resume Tailoring Agent** (Strategist → HITL #1 → Writer → Compile/QA Critic reflection loop → HITL #2).
6. **Phase 6: Resume Manager** *(depends on Phase 5)*
   - *Scope:* Implement **Resume Manager Agent** for master resume deduplication (SHA-256), `parent_version_id` lineage governance, structured bullet diffing, archival/rollback, and active-master promotion (with HITL).
7. **Phase 7: Frontend Integration** *(depends on Phases 3–6)*
   - *Scope:* Upgrade `frontend/` with real SSE streaming (`OrchestratorStreamPanel`), HITL approval & gap-clarification modals, side-by-side bullet diff viewer, embedded PDF preview/download, Application Kanban/Tracker, Prioritisation Matrix, and Resume Version History. Fix `checkHealth()` endpoint URL.
8. **Phase 8: Testing and Evaluation** *(depends on Phase 7)*
   - *Scope:* Create `tests/integration/` (real PostgreSQL + Alembic + `PostgresSaver` tests), end-to-end CareerOS orchestrator tests, anti-fabrication invariant test suite (0% hallucination rate), LaTeX compilation benchmarks, Docker Compose production manifests (`backend`, `frontend`, `db`), and full CI green validation.

---

## 9. Recommended First Implementation Steps (Phase 1 Entry Criteria)

Before writing Phase 1 code:
1. Run `black app/ingestion/fetchers/playwright_fetcher.py` (or fix formatting) so the baseline CI lint/format gate is 100% green.
2. Add `google-genai` to `pyproject.toml` / `requirements.txt` and `GEMINI_API_KEY` / `GEMINI_MODEL` to `app/config/settings.py` (while keeping `MISTRAL_API_KEY` deprecated/optional until cutover is verified).
3. Implement `app/ai/base.py` and `app/ai/gemini_client.py` with structured JSON schema support, retry/backoff, and token/latency logging, then swap the three `MistralClient` call sites one by one with mocked unit tests.
