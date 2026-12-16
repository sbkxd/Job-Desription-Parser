# JD Skill Intelligence & Resume Compatibility Platform — Complete Repository Audit & Agentic AI Extension Blueprint

**Repository Root:** `JD Parser/` (`d:\Altrosyn - JD Parser\JD Parser`)
**Audit Basis:** Direct inspection of backend source (`app/`), frontend source (`frontend/src/`), Alembic migrations (`alembic/`), tests (`tests/`), CI/config files, and project documentation (`README.md`, `architecture.md`, `implementation_plan.md`, `tasks.md`, `CHANGELOG.md`, `intent_matrix_results.md`, `frontend/docs/`).
**Scope:** Inspection and architectural planning only. No source code was modified during this audit.

---

## Table of Contents

1. [Repository Orientation: Most Important Files to Inspect First](#1-repository-orientation-most-important-files-to-inspect-first)
2. [Project Overview and Functional Explanation](#2-project-overview-and-functional-explanation)
3. [Current System Architecture](#3-current-system-architecture)
4. [Complete Feature Breakdown & Implementation Status](#4-complete-feature-breakdown--implementation-status)
5. [AI, Machine Learning, and LLM Analysis](#5-ai-machine-learning-and-llm-analysis)
6. [API and Database Documentation](#6-api-and-database-documentation)
7. [Frontend and User Experience](#7-frontend-and-user-experience)
8. [Current Limitations, Technical Debt, and Documentation Discrepancies](#8-current-limitations-technical-debt-and-documentation-discrepancies)
9. [Proposed Agentic AI Extension: Autonomous Resume Tailoring](#9-proposed-agentic-ai-extension-autonomous-resume-tailoring)
10. [Additional Agentic AI Project Ideas](#10-additional-agentic-ai-project-ideas)
11. [Recommended Project Direction & Implementation Roadmap](#11-recommended-project-direction--implementation-roadmap)
12. [Glossary of Technical Terms](#12-glossary-of-technical-terms)

---

## 1. Repository Orientation: Most Important Files to Inspect First

An engineer onboarding to this repository should inspect the files below in order to understand the true runtime behaviour (rather than relying on `README.md`, which contains multiple outdated or aspirational claims):

| Priority | File Path | Why Inspect It First |
| :--- | :--- | :--- |
| **1** | `app/main.py` | FastAPI app factory (`create_app`), lifespan management, CORS, logging middleware, and router mounting (including duplicate root vs `/api/v1` mounts). |
| **2** | `app/api/v1/router.py` | Aggregates all nine v1 endpoint routers (`/health`, `/preprocess`, `/extract`, `/normalize`, `/reviews`, `/pipeline`, `/resume`, `/compatibility`, recommendations). |
| **3** | `app/orchestration/graph/pipeline_graph.py` | The **only** compiled LangGraph `StateGraph` (`workflow_graph`) in the repository; wires the 8-node JD parsing workflow and auto-generates `docs/graphs/pipeline_flow.md` on import. |
| **4** | `app/orchestration/state/state.py` | Defines `PipelineState` (`TypedDict`) and the `append_list` / `update_dict` reducers shared across JD pipeline nodes. |
| **5** | `app/orchestration/services/pipeline_service.py` | Executes `workflow_graph.ainvoke(...)`, creates `Job`, `ProcessingRun`, and `PipelineEvent` records, and serializes `PipelineState` (excluding `db`) to PostgreSQL. |
| **6** | `app/orchestration/mistral/mistral_client.py` | The single LLM gateway (`MistralClient` using `mistralai.client.Mistral` and `mistral-small-latest`) with JSON mode, retry backoff, and response validation (`ResponseParser`). |
| **7** | `app/extraction/skills/skills_extractor.py` & `app/extraction/models/deberta_loader.py` | Reveals how JD skill extraction actually works (a 75-item regex gazetteer paired with an un-fine-tuned `microsoft/deberta-v3-small` token classification head). |
| **8** | `app/normalization/services/normalization_service.py` & `app/normalization/taxonomy/taxonomy_repository.py` | Implements the 4-stage ESCO skill normalization cascade (Exact → Alias → RapidFuzz → `all-MiniLM-L6-v2` cosine similarity) over 36 base ESCO + 2 custom skills. |
| **9** | `app/resume/services/service.py` & `app/resume/extraction/extractor.py` | Shows that resume parsing uses `pdfminer.six` + a single Mistral LLM call (`ResumeExtractor`) followed by `SkillNormalizationService`, with **no database persistence**. |
| **10** | `app/compatibility/scoring/scoring.py` | Implements `CompatibilityEngine`—a purely deterministic weighted scorer (50% skills, 25% experience, 10% education, 10% projects, 5% certifications) with substring matching. |
| **11** | `app/recommendations/services/service.py` & `app/recommendations/prompts/prompts.py` | Calls `CompatibilityService` then `MistralClient` to produce `ResumeOptimizationReport` (advisory improvements, ATS keywords, readiness score, tailored summary). |
| **12** | `app/models/models.py` | Defines all 7 SQLAlchemy 2.0 ORM tables (`jobs`, `skills`, `job_skills`, `review_queue`, `processing_runs`, `pipeline_events`, `audit_logs`). |
| **13** | `frontend/src/components/InputSection.tsx` & `frontend/src/services/api.ts` | Shows the actual 4-call client-side orchestration sequence and the timer-simulated progress bar in `PipelineVisualizer.tsx`. |
| **14** | `frontend/src/components/ResultsDashboard.tsx` & `frontend/src/store/useStore.ts` | Shows which API fields are rendered vs ignored in the UI, Recharts visualizations, JSON/CSV exports, and `localStorage` history. |

---

## 2. Project Overview and Functional Explanation

### 2.1 What Problem Does the Project Solve?

Recruitment workflows generate two messy, incompatible document streams:
1. **Unstructured Job Descriptions (JDs)** published across job boards (Naukri, Indeed, Foundit) and Applicant Tracking Systems (Greenhouse, Lever, Workable, Taleo, Ashby) or shared as PDFs. They mix actual role requirements with HTML navigation clutter, EEO/legal disclaimers, marketing copy, and inconsistent skill naming (e.g., `"Postgres"` vs `"PostgreSQL"`, `"ReactJS"` vs `"React"`).
2. **Unstructured Candidate Resumes (PDFs)** written in arbitrary layouts, phrasing, and formatting styles.

The platform converts both inputs into structured JSON profiles, standardizes skills against a canonical ESCO-style taxonomy (`esco_skills.json` + custom JSON extensions), scores candidate-to-job compatibility deterministically, and generates advisory ATS/content recommendations via Mistral AI.

### 2.2 Why Is This Problem Worth Solving?

- **For job seekers:** Manual tailoring is slow and guesswork-driven; candidates miss exact ATS keywords or fail to see whether a gap is a hard requirement versus a nice-to-have.
- **For recruiters and HR tech teams:** Keyword search without taxonomy normalization fails on synonyms (`JS` vs `JavaScript`, `Golang` vs `Go`), while pure black-box LLM scoring lacks auditability and deterministic repeatability.
- **For an Agentic AI engineering foundation:** The platform already separates deterministic parsing/scoring from LLM reasoning, tracks pipeline runs in PostgreSQL, and exposes modular services—making it a strong substrate for adding autonomous, constraint-bound resume tailoring agents.

### 2.3 Intended Users

- **Job Seekers / Candidates (Primary active UI persona):** Use the Next.js wizard to upload a target JD (URL or PDF) and their resume PDF, inspect their compatibility score, review missing keywords, and read Mistral-generated improvement advice.
- **Talent Acquisition / Operations Reviewers (Backend-only today):** Intended to inspect low-confidence or out-of-taxonomy skills via the `/api/v1/reviews` REST endpoints (approve, reject, or correct skill mappings in PostgreSQL).
- **Backend / AI Developers:** Consume modular REST endpoints (`/preprocess/segment`, `/extract`, `/normalize/skills`, `/pipeline/run/*`, `/pipeline/debug/{job_id}`) or internal MCP tool wrappers (`app/orchestration/mcp/`).

### 2.4 Primary Features

1. **Job Description Ingestion & Noise Filtering:** Fetches JD web pages (via `RequestsFetcher` or headless Chromium `PlaywrightFetcher`), extracts main text (`TrafilaturaParser`), cleans unicode/bullets (`TextCleaner`), removes platform/ATS/legal noise (`NoiseFilterService`, `BoilerplateDetector`), and segments lines into 6 canonical sections (`responsibilities`, `requirements`, `nice_to_have`, `about_company`, `benefits`, `other`).
2. **JD Information Extraction:** Extracts skill mentions (regex gazetteer + HuggingFace token classification pipeline), min/max years of experience (regex), seniority level (title/content/experience heuristics), and line-level requirement priority (`Required`, `Preferred`, `Optional`).
3. **ESCO Taxonomy Normalization:** Maps raw skill names to canonical ESCO IDs using a 4-matcher cascade (exact, alias, RapidFuzz fuzzy, `all-MiniLM-L6-v2` embeddings) ranked by `CandidateRanker`.
4. **Confidence Evaluation, Mistral Fallback & Human Review Queue:** Flags skills with confidence `< 0.90` or `esco_id == "unmapped"`, routes them through `mistral_resolution_node` for category/match suggestions, and persists `ReviewQueue` + `AuditLog` records.
5. **Resume Intelligence:** Extracts text from uploaded PDFs via `pdfminer.six`, parses structured candidate profiles (education, work history, projects, skills, certifications, summary, achievements, publications) via Mistral AI, and normalizes skills via `SkillNormalizationService`.
6. **Compatibility Scoring:** Computes a deterministic 0–100 compatibility score across 5 weighted dimensions, matched/missing/additional skills, experience/education matches, and tiered gaps/strengths.
7. **Advisory Recommendations & ATS Analysis:** Sends the Resume, Job, and Compatibility reports to Mistral AI (`mistral-small-latest`) to produce section-level improvement advice, ATS keyword recommendations, a readiness score, and a grounded tailored summary.
8. **Interactive Web Dashboard:** A 3-step Next.js wizard, simulated pipeline progress visualizer, 5-tab results dashboard (`Compatibility Analysis`, `ATS & Improvement advice`, `Job Intelligence`, `Resume Intelligence`, `Analytics`), JSON/CSV export, and browser `localStorage` history.

### 2.5 Complete User Journey

#### From a Normal User's Perspective
1. The user lands on `http://localhost:3000/`, sees the dark-themed hero section, and clicks **Get Started** (or scrolls to `#analyze-section`).
2. **Step 1 (Job Description):** Chooses **Job URL** (pastes an `http(s)://` link) or **Job PDF File** (drags & drops or selects a `.pdf` file; a local progress bar animates to 100% immediately upon file selection before upload). Clicks **Continue to Resume Upload**.
3. **Step 2 (Resume PDF):** Uploads a `.pdf` resume file and clicks **Continue**.
4. **Step 3 (Run Matcher):** Reviews the summary of target job + resume filename and clicks **Analyze & Optimize Resume**.
5. **Live Progress View:** `PipelineVisualizer` appears and animates 7 stages (`Ingestion`, `Segmentation`, `Extraction`, `Normalization`, `Compatibility`, `Recommendations`, `Final Report`).
6. **Results Dashboard:** Once all 4 backend HTTP requests succeed, `ResultsDashboard` renders:
   - Overall **Compatibility Rating** (0–100%) and **Tailored Professional Summary**
   - **Matched Skills**, **Missing Target Skills**, **Key Alignment Strengths**, and **Critical Missing Gaps**
   - **ATS & Improvement advice** tab (Application Readiness % gauge, ATS Keyword Gap Analysis, Section-Level Resume Improvements)
   - **Job Intelligence** tab (Title, Company, Location, Seniority, Experience range, Responsibilities, Qualifications)
   - **Resume Intelligence** tab (Candidate Name, Experience Years, Certifications, Education, Work Experience timeline, Notable Projects)
   - **Analytics** tab (Recharts Bar, Radar, and Area charts)
   - **Export actions:** Copy JSON, Export JSON, Export CSV, plus a **Recent Analyses History** grid persisted in `localStorage`.

#### From an Engineer's Perspective (What Actually Happens Internally)
Note a crucial architectural fact: **the frontend does not call a single end-to-end backend orchestrator**. Instead, `handleRunAnalysis()` in `frontend/src/components/InputSection.tsx` sequentially executes **four independent REST calls**, while `simulatePipelineStages()` fires `setTimeout` callbacks to animate the middle stages:
1. `POST /api/v1/pipeline/run/url` (or `/upload`) → Runs the **LangGraph JD Pipeline** (8 nodes, persists `Job`, `Skill`, `JobSkill`, `ProcessingRun`, `PipelineEvent`, and optional `ReviewQueue` to PostgreSQL) → returns `JobIntelligenceReport`.
2. `POST /api/v1/resume/analyze` → Saves uploaded PDF temporarily under `uploads/resumes/`, parses text via `pdfminer.six`, calls **Mistral API** (`ResumeExtractor`), normalizes skills via `SkillNormalizationService`, deletes temp PDF, returns `ResumeIntelligenceReport` (nothing saved to DB).
3. `POST /api/v1/compatibility/analyze` → Sends both JSON reports back to the backend, runs deterministic `CompatibilityEngine.analyze(resume, job)`, returns `CompatibilityReport` (nothing saved to DB).
4. `POST /api/v1/resume/recommendations` → Sends both JSON reports back to the backend, **re-runs** `CompatibilityEngine.analyze(resume, job)`, calls **Mistral API** (`RecommendationService`), and returns `ResumeOptimizationReport` (nothing saved to DB).

### 2.6 Internal Flow: Uploading/Submitting a Job Description

When a job URL or PDF hits `POST /api/v1/pipeline/run/url`, `/run/pdf`, or `/run/upload` (`app/api/v1/endpoints/pipeline.py`):
1. If `/run/upload`, the API validates the `.pdf` extension and saves the uploaded file permanently (not deleted!) to `uploads/<uuid>.pdf`.
2. `PipelineService.run_pipeline()` (`app/orchestration/services/pipeline_service.py`) generates a `job_id` and `run_id`, inserts a placeholder `Job(status=PROCESSING)` and `ProcessingRun(status="started")` into PostgreSQL, constructs the initial `PipelineState`, and calls `await workflow_graph.ainvoke(initial_state)`.
3. **`fetch_jd_node`:** Delegates to `FetchJDTool.execute()`.
   - For PDF: uses `pdfminer.high_level.extract_text(pdf_path)`.
   - For URL: `SourceDetector.detect(url)` classifies the platform. If Greenhouse, Lever, or Workable (`requires_javascript == True`), it tries `PlaywrightFetcher` (headless Chromium) and falls back to `RequestsFetcher` on failure; all other URLs use `RequestsFetcher`. Then `TrafilaturaParser.parse(html, url)` extracts clean text and metadata (`title`, `word_count`, etc.).
4. **`segment_node`:** Passes `raw_document` to `SegmentationService.segment()`, which runs `TextCleaner` → `NoiseFilterService` → `BoilerplateDetector` → `SectionSegmenter` (via `HeadingDetector` + `HeadingNormalizer`) → `SectionClassifier` → `SectionPurifier` (via `ContentTypeClassifier`), producing `segmented_document` (`dict[str, list[str]]` across the 6 `SectionType` buckets).
5. **`extract_node`:** Passes `segmented_document` to `ExtractionService.extract()`, running:
   - `SkillsExtractor` (75-skill regex gazetteer on `responsibilities`, `requirements`, `nice_to_have` + HuggingFace `DebertaLoader` NER pipeline)
   - `ExperienceExtractor` (regex min/max/exact years)
   - `SeniorityExtractor` (title scan → content frequency → experience fallback)
   - `RequirementClassifier` (`Required` / `Preferred` / `Optional` regex per line)
6. **`normalize_node`:** Passes extracted skill names to `SkillNormalizationService.normalize()`, which runs `ExactMatcher` → `AliasMatcher` → `FuzzyMatcher` (RapidFuzz ≥ 85) → `EmbeddingMatcher` (`all-MiniLM-L6-v2` cosine similarity ≥ 0.50) and selects the best candidate via `CandidateRanker`. Unmatched skills become `esco_id="unmapped", confidence=0.0, match_method="none"`.
7. **`review_eval_node` & `review_router`:** `ConfidenceEvaluator` checks each normalized skill (`confidence < 0.90` or `match_method == "none"`). If any skill is `PENDING`, `needs_mistral = True` and the graph routes to `mistral_resolution` → `review_queue` → `persistence`; otherwise it routes directly to `persistence`.
8. **`mistral_resolution_node`:** For each flagged skill, extracts a surrounding context snippet from `raw_document` and calls `MistralClient.generate_structured()`:
   - `OUT_OF_TAXONOMY` → `review_assistance.md` prompt → `ReviewAssistanceSchema` (`category`, `confidence`).
   - Low-confidence match → `ambiguous_skill_resolution.md` prompt → `AmbiguousSkillSchema` (`selected_skill`, `reason`).
   *(Note: If `MISTRAL_API_KEY` is missing or fails, errors are caught per-skill in `resolution_item["error"]` without failing the node.)*
9. **`review_queue_node`:** Merges Mistral suggestions into `flagged_skills` and serializes `{"skills": merged_skills}` into `review_result["flagged_reasons"]`.
10. **`persistence_node`:** Merges the `Job` record, inserts/reuses `Skill` records, creates `JobSkill` links (hardcoded `RequirementType.MUST_HAVE`), and inserts a `ReviewQueue` row if `needs_review` is true.
11. **`PipelineService` post-processing:** Records `PipelineEvent` rows for traversed nodes using `execution_metadata`, updates `ProcessingRun` (`status`, `duration_ms`, `completed_at`, `pipeline_state` JSON), and returns `final_state`.
12. **`ResponseBuilder.build_report(final_state)`:** Calls `JobIntelligenceFormatter.format(state)` to shape the public `JobIntelligenceReport` response.

### 2.7 Internal Flow: Uploading a Resume

When a resume PDF is uploaded to `POST /api/v1/resume/analyze` (or `/resume/analyze`):
1. `analyze_resume()` in `app/api/v1/endpoints/resume_api.py` validates `.pdf` suffix, writes bytes to `uploads/resumes/<uuid>.pdf`, and calls `ResumeService().analyze_resume(file_path)`.
2. `ResumeParser.parse()` extracts raw text via `pdfminer.high_level.extract_text(pdf_path)`.
3. `ResumeExtractor.extract(raw_text)` sends the entire raw resume text with `SYSTEM_PROMPT` to `MistralClient.generate_structured(..., schema=ResumeIntelligenceReport, prompt_version="resume_extraction_v1")`.
4. `SkillNormalizationService.normalize()` normalizes every `raw_skill` extracted by Mistral against the local ESCO + custom taxonomy, replacing `report.skills` with normalized `ResumeSkill` items (`raw_skill`, `normalized_skill`, `confidence`, `esco_id`).
5. The temporary PDF is deleted in a `finally` block, and `ResumeIntelligenceReport` is returned to the caller (stateless; nothing is written to PostgreSQL).

### 2.8 How the System Compares a Resume Against a Job Description

`CompatibilityEngine.analyze(resume, job)` in `app/compatibility/scoring/scoring.py` performs a **100% deterministic, rule-based comparison** (no LLM calls, no vector embeddings):
- **Skill Matching (`_match_skills`):** Lowercases `job.skills.required` and `job.skills.preferred`, and compares against the union of `resume.skills` (`normalized_skill` + `raw_skill`). A JD skill matches if it equals or is a substring (bidirectional `s_lower in cs or cs in s_lower`) of any candidate skill.
- **Weighted Skill Score (`_score_skills`):** Required JD skills carry weight `1.0`; preferred JD skills carry weight `0.5`. Score = `(earned_weight / total_weight) * 100` (defaults to `100.0` if JD lists no skills).
- **Experience Score (`_score_experience`):** `min(100.0, (candidate_years / required_min_years) * 100.0)` (defaults to `100.0` if `required == 0` or `None`).
- **Education Score (`_match_education`):** Maps degree text into levels `4` (PhD), `3` (Master's/MBA), `2` (Bachelor's/BTech/BE), `1` (other). Returns `100.0` if `candidate_max_level >= required_level` (or no degree required), else `0.0`.
- **Projects Score (`_score_projects`):** `0.0` if no projects; otherwise checks overlap between `skills.matched` and project `technologies`/descriptions: `min(100.0, len(overlap) * 20.0)` if overlap > 0, else `30.0`.
- **Certifications Score (`_score_certifications`):** `100.0` if any resume certification appears in `job.qualifications` (or if `job.qualifications` is empty), `70.0` if candidate has certifications without JD match, `0.0` otherwise.
- **Composite Score:** `round(0.50 * skills + 0.25 * experience + 0.10 * education + 0.10 * projects + 0.05 * certifications)`.
- **Gap & Strength Analysis:** Categorizes missing required skills and experience gaps ≥ 2.0 years as `critical_gaps`; missing preferred skills, experience gaps < 2.0 years, and degree mismatches as `moderate_gaps`; missing projects or missing certifications mentioned in qualifications as `minor_gaps`.

### 2.9 How Recommendations Are Generated

`RecommendationService.generate_recommendations(resume, job)` (`app/recommendations/services/service.py`):
1. Runs `CompatibilityService.analyze_compatibility(resume, job)` to produce a fresh `CompatibilityReport`.
2. Serializes `resume` (`ResumeIntelligenceReport`), `job` (`JobIntelligenceReport`), and `compat_report` (`CompatibilityReport`) as pretty-printed JSON and injects them into `USER_PROMPT_TEMPLATE`.
3. Calls `MistralClient.generate_structured(..., schema=MistralRecommendationsResponse, system_prompt=SYSTEM_PROMPT, prompt_version="resume_optimization_v1")` with strict anti-fabrication rules in `SYSTEM_PROMPT`.
4. Combines deterministic compatibility fields (`compatibility_score`, `matched_skills`, `missing_skills`, `critical_gaps`, `strengths`) with Mistral's output (`resume_improvements`, `ats_recommendations`, `application_readiness_score`, `application_readiness_recommendation`, `tailored_summary`) into `ResumeOptimizationReport`.

### 2.10 What Does the Final Output Look Like?

In the web UI, the combined output spans four JSON objects held in Zustand (`useStore.ts`):
- **`JobIntelligenceReport`**: `job_information`, `role_profile`, `skills` (`required`, `preferred`, `normalized`), `education_requirements`, `responsibilities`, `qualifications`, `technology_stack`, `review_summary`.
- **`ResumeIntelligenceReport`**: `candidate_profile` (name, education, `years_experience`, certifications, summary, achievements, publications), `skills` (with ESCO ID & confidence), `experience`, `projects`.
- **`CompatibilityReport`**: `compatibility_score` (0–100), `skill_match`, `experience_match`, `education_match`, `gap_analysis`, `strength_analysis`.
- **`ResumeOptimizationReport`**: compatibility summary + `resume_improvements` (`type`, `section`, `message`), `ats_recommendations` (`keyword`, `coverage_status`, `recommendation`), `application_readiness_score` (0–100), `application_readiness_recommendation`, and `tailored_summary`.

---

## 3. Current System Architecture

### 3.1 Layer-by-Layer Architecture Summary

- **Frontend Architecture (`frontend/`):** Next.js `16.2.9` (App Router) + React `19.2.4` + TypeScript + Tailwind CSS v4 + Framer Motion + Recharts + Zustand (`useStore.ts`) + TanStack React Query provider (`Providers.tsx` — configured in `layout.tsx` though `ApiService` uses direct `fetch` calls rather than `useQuery`/`useMutation`). Single-route SPA (`src/app/page.tsx`).
- **Backend Architecture (`app/`):** FastAPI (`0.136.3`) modular monolith organized by domain (`ingestion`, `preprocessing`, `extraction`, `normalization`, `review`, `orchestration`, `presentation`, `resume`, `compatibility`, `recommendations`, `repositories`, `models`, `database`, `config`, `logging`).
- **Database Architecture (`app/database/`, `app/models/`, `alembic/`):** PostgreSQL (via `asyncpg` for FastAPI runtime and `psycopg` for Alembic migrations), SQLAlchemy `2.0.50` async ORM, 5 Alembic revisions managing 7 tables. Only the **JD Pipeline** and **Review Queue** persist to PostgreSQL; Resume, Compatibility, and Recommendations are **stateless**.
- **AI / ML Architecture:**
  - Local HF `transformers` (`microsoft/deberta-v3-small`) in `DebertaLoader` (loaded lazily in `ModelManager`, un-fine-tuned token classification head).
  - Local `sentence-transformers` (`all-MiniLM-L6-v2`) in `TaxonomyRepository` (eagerly loaded and encodes 38 taxonomy skills on first instantiation).
  - Remote **Mistral AI API** (`mistral-small-latest`) via `mistralai` SDK v2 in `MistralClient` for three distinct tasks: low-confidence JD skill disambiguation, full resume JSON extraction, and resume optimization recommendations.
- **Agent & Workflow Orchestration:** One LangGraph `StateGraph` (`app/orchestration/graph/pipeline_graph.py`) with 8 nodes and 1 conditional edge (`review_router`) for JD parsing. No LangGraph workflow exists for Resume, Compatibility, or Recommendations.
- **MCP Framework (`app/orchestration/mcp/`):** An internal Python class hierarchy (`BaseMCPTool`, `MCPToolRegistry`) wrapping 4 tools (`fetch_jd`, `run_ner`, `lookup_taxonomy`, `save_parsed_jd`) with Pydantic input schemas. **No MCP protocol server** (stdio/HTTP/SSE using the `mcp` package) is exposed, and `MCPToolRegistry` is unused at runtime.
- **External Integrations:** Mistral AI REST API (`api.mistral.ai`), Hugging Face Hub (model weights download/cache), arbitrary external job websites (via `requests` and headless Chromium via `playwright`).
- **Document Processing:** HTML extraction via `trafilatura` (with optional `bs4` fallback; note `beautifulsoup4` is not declared in `pyproject.toml`/`requirements.txt`); PDF extraction via `pdfminer.six` (`PyMuPDF` is installed in `requirements.txt` but unused in `app/`).

### 3.2 Architecture & Workflow Diagrams

#### Diagram 1: High-Level System Architecture (Actual Implementation)

```mermaid
flowchart LR
    User([User Browser]) --> NextJS["Next.js 16 Frontend\n(page.tsx + InputSection + useStore)"]
    NextJS -- "1. POST /api/v1/pipeline/run/url or /upload" --> FastAPI["FastAPI Backend\n(app/main.py)"]
    NextJS -- "2. POST /api/v1/resume/analyze" --> FastAPI
    NextJS -- "3. POST /api/v1/compatibility/analyze" --> FastAPI
    NextJS -- "4. POST /api/v1/resume/recommendations" --> FastAPI

    FastAPI --> JDPipe["LangGraph JD Pipeline\n(pipeline_graph.py)"]
    FastAPI --> ResSvc["ResumeService\n(Stateless)"]
    FastAPI --> CompatSvc["CompatibilityService\n(Stateless)"]
    FastAPI --> RecSvc["RecommendationService\n(Stateless)"]
    FastAPI --> RevSvc["ReviewService\n(/api/v1/reviews/* - No UI)"]

    JDPipe --> Web["External Job URLs\n(Requests / Playwright)"]
    JDPipe --> HF["Local ML Models\n(DeBERTa-v3-small + MiniLM-L6-v2)"]
    JDPipe --> Mistral["Mistral API\n(mistral-small-latest)"]
    JDPipe --> PG[("PostgreSQL 15\n7 Tables")]

    ResSvc --> PDFMiner["pdfminer.six"]
    ResSvc --> Mistral
    ResSvc --> HF

    RecSvc --> CompatSvc
    RecSvc --> Mistral
    RevSvc --> PG
```

**Data Flow Explanation:** The browser orchestrates the 4-step workflow sequentially over HTTP/JSON. Only `JDPipe` (and `RevSvc` via direct API calls) reads/writes PostgreSQL; `ResSvc`, `CompatSvc`, and `RecSvc` hold no DB state and pass JSON payloads back through the Next.js client.

#### Diagram 2: Backend Component Architecture

```mermaid
flowchart TB
    subgraph API["API Layer (app/api/v1/endpoints/)"]
        EP_Pipe["pipeline.py"]
        EP_Res["resume_api.py"]
        EP_Comp["compatibility_api.py"]
        EP_Rec["recommendations_api.py"]
        EP_Rev["review.py"]
        EP_Mod["health.py / preprocessing.py / extraction.py / normalization.py"]
    end

    subgraph Orch["Orchestration & AI Clients (app/orchestration/)"]
        Graph["pipeline_graph.py (LangGraph)"]
        MCP["mcp/ (FetchJDTool used directly; Registry unused)"]
        MistralC["mistral/MistralClient"]
    end

    subgraph Core["Domain Services"]
        Ing["ingestion/ (SourceDetector, Requests/Playwright, Trafilatura)"]
        Prep["preprocessing/ (TextCleaner, NoiseFilter, Boilerplate, Segmenter)"]
        Ext["extraction/ (Skills, Experience, Seniority, Requirements)"]
        Norm["normalization/ (Exact, Alias, RapidFuzz, MiniLM Embeddings)"]
        Rev["review/ (ConfidenceEvaluator, OutOfTaxonomy, AuditTrail)"]
        Res["resume/ (ResumeParser, ResumeExtractor, ResumeService)"]
        Comp["compatibility/ (CompatibilityEngine)"]
        Rec["recommendations/ (RecommendationService)"]
    end

    subgraph Data["Persistence (app/models/, app/repositories/)"]
        ORM["SQLAlchemy 2.0 Async Models (7 tables)"]
        Repos["JobRepository / SkillRepository (mostly unused by nodes)"]
    end

    EP_Pipe --> Graph
    Graph --> MCP
    MCP --> Ing
    Graph --> Prep
    Graph --> Ext
    Graph --> Norm
    Graph --> Rev
    Graph --> MistralC
    Graph --> ORM

    EP_Res --> Res
    Res --> Norm
    Res --> MistralC

    EP_Comp --> Comp
    EP_Comp --> Res
    EP_Comp --> Graph

    EP_Rec --> Rec
    Rec --> Comp
    Rec --> MistralC

    EP_Rev --> Rev
    Rev --> ORM
```

#### Diagram 3: Job Description Processing Workflow (LangGraph `workflow_graph`)

```mermaid
flowchart TD
    Start([__start__]) --> Fetch["fetch_jd_node\n(FetchJDTool: PDF / Playwright / Requests + Trafilatura)"]
    Fetch --> Segment["segment_node\n(SegmentationService: Clean, Noise Filter, Boilerplate, Segment, Purify)"]
    Segment --> Extract["extract_node\n(ExtractionService: Gazetteer+DeBERTa, Experience, Seniority, Req Classifier)"]
    Extract --> Normalize["normalize_node\n(SkillNormalizationService: Exact -> Alias -> Fuzzy -> Embeddings)"]
    Normalize --> RevEval["review_eval_node\n(ConfidenceEvaluator: threshold 0.90)"]

    RevEval -- "needs_mistral == True\n(any confidence < 0.90 or unmapped)" --> MistralRes["mistral_resolution_node\n(MistralClient: Out-of-Taxonomy or Ambiguous Skill)"]
    RevEval -- "needs_mistral == False" --> Persist["persistence_node\n(Upsert Job, Skill, JobSkill, ReviewQueue)"]

    MistralRes --> RevQueue["review_queue_node\n(Merge Mistral suggestions into flagged_reasons JSON)"]
    RevQueue --> Persist
    Persist --> End([__end__])
```

**Data Flow Explanation:** Every node receives `PipelineState` and returns partial dict updates merged via LangGraph (`errors` appended by `append_list`, `execution_metadata` merged by `update_dict`). `PipelineService` wraps the graph invocation with `ProcessingRun` and `PipelineEvent` persistence.

#### Diagram 4: Resume Processing Workflow (`ResumeService`)

```mermaid
flowchart LR
    PDF["Uploaded Resume PDF\n(uploads/resumes/<uuid>.pdf)"] --> Parser["ResumeParser.parse\n(pdfminer.high_level.extract_text)"]
    Parser --> RawText["Raw Resume Text"]
    RawText --> Extractor["ResumeExtractor.extract\n(MistralClient: mistral-small-latest + SYSTEM_PROMPT)"]
    Extractor --> Schema["ResumeIntelligenceReport\n(candidate_profile, skills, experience, projects)"]
    Schema --> Norm["SkillNormalizationService.normalize\n(Exact -> Alias -> Fuzzy -> MiniLM Embeddings)"]
    Norm --> Final["Normalized ResumeIntelligenceReport\n(JSON returned; temp PDF deleted)"]
```

#### Diagram 5: Resume–Job Compatibility Workflow (`CompatibilityService` & `CompatibilityEngine`)

```mermaid
flowchart TD
    ResIn["ResumeIntelligenceReport"] --> Engine["CompatibilityEngine.analyze"]
    JobIn["JobIntelligenceReport"] --> Engine
    Engine --> SM["_match_skills\n(Lowercase + bidirectional substring match)"]
    Engine --> EM["_match_experience\n(required_min - candidate_years)"]
    Engine --> EdM["_match_education\n(Degree tier hierarchy: 1..4)"]
    SM & EM & EdM --> Score["_calculate_scores\n(0.50*Skills + 0.25*Exp + 0.10*Edu + 0.10*Proj + 0.05*Cert)"]
    SM & EM & EdM --> Gaps["_analyze_gaps\n(critical, moderate, minor)"]
    SM & EM & EdM --> Strengths["_analyze_strengths"]
    Score & Gaps & Strengths --> Report["CompatibilityReport (0-100)"]
```

#### Diagram 6: Existing AI / LLM Workflow

```mermaid
flowchart TB
    subgraph LocalNLP["Local Pretrained / Heuristic NLP"]
        Deb["DeBERTa-v3-small Token Classifier\n(Randomly initialized head in DebertaLoader)"]
        MiniLM["SentenceTransformer all-MiniLM-L6-v2\n(384-dim cosine similarity in EmbeddingMatcher)"]
    end

    subgraph MistralGateway["Remote LLM: MistralClient (mistral-small-latest, JSON mode, up to 3 retries)"]
        Call1["1. JD Skill Fallback\nmistral_resolution_node\nSchemas: ReviewAssistanceSchema / AmbiguousSkillSchema"]
        Call2["2. Resume Structured Extraction\nResumeExtractor\nSchema: ResumeIntelligenceReport"]
        Call3["3. Resume Advisory Optimization\nRecommendationService\nSchema: MistralRecommendationsResponse"]
    end

    Call1 & Call2 & Call3 --> Parser["ResponseParser.parse_and_validate\n(Strip markdown fences, json.loads, Pydantic validation)"]
```

#### Diagram 7: Component Implementation Reality Matrix (Implemented vs Planned/Missing)

| Component / Claim | Reality Status | Evidence in Codebase |
| :--- | :--- | :--- |
| **LangGraph JD Pipeline** (`fetch` → `persistence`) | **IMPLEMENTED** | `app/orchestration/graph/pipeline_graph.py`, `app/orchestration/nodes/*` |
| **LangGraph Compatibility & Recommendation Graph** | **NOT FOUND** | Shown in `README.md` §7.2; no graph exists—frontend chains 4 REST endpoints sequentially. |
| **Human Review REST API & DB Queue** | **IMPLEMENTED** | `app/api/v1/endpoints/review.py`, `app/review/*` |
| **Human Review Frontend Dashboard** | **NOT FOUND** | Claimed in `README.md` §14 & §19; zero UI components call `/api/v1/reviews/*`. |
| **MCP Tool Python Wrappers (`BaseMCPTool`)** | **IMPLEMENTED (Internal Only)** | `app/orchestration/mcp/*.py` (`FetchJDTool` used directly by `fetch_node.py`). |
| **MCP Protocol Server & `MCPToolRegistry` Usage** | **PLACEHOLDER / UNUSED** | `mcp/` folder has only `.gitkeep`; `MCPToolRegistry` is never instantiated in `app/`; `mcp` library never imported. |
| **Fine-tuned DeBERTa Skill NER** | **PARTIALLY IMPLEMENTED** | `DebertaLoader` loads base `microsoft/deberta-v3-small` with a randomly initialized classification head (`README.md` implies fine-tuned NER). |
| **Vector-similarity Compatibility Matching** | **NOT FOUND** | `README.md` §3 claims vector cosine similarity in Compatibility Engine; `CompatibilityEngine` uses lowercase + substring checks only. |
| **Docker Production Deployment** | **PLACEHOLDER** | `Dockerfile` is 7 lines (`CMD ["python"]`); `docker-compose.yml` has no working `app` build or `frontend` service. |
| **Integration Tests (`tests/integration/`)** | **NOT FOUND** | Referenced in `.github/workflows/ci.yml` and `README.md` §17; directory does not exist. |
| **Unused Domain Subpackages** | **PLACEHOLDER** | `app/compatibility/gap_analysis/`, `app/compatibility/recommendations/`, `app/recommendations/mistral/`, `app/resume/normalization/`, `app/resume/validators/`, `infra/`, `scripts/` contain only `__init__.py` or `.gitkeep`. |

---

## 4. Complete Feature Breakdown & Implementation Status

| Feature Name | Purpose | User Input | Processing Steps & Modules | Frontend Components | Backend Endpoints | DB Interaction | AI/ML / LLM | Output Produced | Error Handling & Limitations | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. JD URL & PDF Ingestion** | Retrieve raw JD text from job boards, ATS pages, or PDFs | `url` string or `.pdf` path/upload | `SourceDetector` → `PlaywrightFetcher` (Greenhouse/Lever/Workable) or `RequestsFetcher` → `TrafilaturaParser` (3-tier fallback); PDF uses `pdfminer.six` inside `FetchJDTool` | `InputSection.tsx` (Step 1) | `POST /api/v1/pipeline/run/url`, `/run/pdf`, `/run/upload` | Saved in `jobs.raw_text` and `jobs.source_url` via `persistence_node` | None (deterministic HTTP/browser/HTML/PDF parsing) | `FetchedDocument` / dict `{raw_text, metadata}` | `bs4` fallback fails back to regex if `beautifulsoup4` isn't installed (missing from deps); uploaded JD PDFs in `uploads/` are never cleaned up; SSRF/arbitrary local `pdf_path` unvalidated | **IMPLEMENTED** |
| **2. JD Cleaning, Noise Filtering & Segmentation** | Clean HTML/unicode, strip boilerplate/board noise, classify 6 sections | `RawDocument` (`raw_text`, optional `source_type`, `source_url`) | `TextCleaner` → `NoiseFilterService` (7 `NoiseRule` classes) → `BoilerplateDetector` → `SectionSegmenter` (`HeadingDetector` + `HeadingNormalizer`) → `SectionClassifier` → `SectionPurifier` (`ContentTypeClassifier`) | None directly (via pipeline) | `POST /api/v1/preprocess/segment` | Indirectly persisted as `segmented_document` inside `processing_runs.pipeline_state` | None (deterministic regex + RapidFuzz ≥ 82 heading match) | `SegmentationResult` containing `SegmentedDocument` | `NoiseFilterService` checks `"linkedin"` source string even though `SourceType` has no `LINKEDIN` enum; `BoilerplateBlock` is discarded when `segment_node` maps sections to dict | **IMPLEMENTED** |
| **3. JD Attribute & Skill Extraction** | Extract skills, min/max years experience, seniority, requirement priority | `segmented_document` (`dict[str, list[str]]`) | `ExtractionService` runs `SkillsExtractor` (gazetteer + `ModelManager`/`DebertaLoader`), `ExperienceExtractor`, `SeniorityExtractor`, `RequirementClassifier` | None directly (via pipeline) | `POST /api/v1/extract` | Saved to `jobs` (`seniority`, `experience_min/max`), `skills`, `job_skills` | `microsoft/deberta-v3-small` token classifier (un-fine-tuned head!) + regex | `ExtractionResult` | DeBERTa head is randomly initialized (noise risk if confidence > 0.6); `ExperienceExtractor` returns on the **first** matching line; `SkillsExtractor` ignores `other` section; `persistence_node` hardcodes `MUST_HAVE` for all `JobSkill` rows | **PARTIALLY IMPLEMENTED** |
| **4. ESCO Skill Normalization** | Map raw skill mentions to canonical ESCO IDs | `list[str]` of skill names | `SkillNormalizationService` loads `TaxonomyRepository` (`esco_skills.json` + `data/custom_taxonomy/*.json`) and runs `ExactMatcher` → `AliasMatcher` → `FuzzyMatcher` → `EmbeddingMatcher` → `CandidateRanker` | None directly (via pipeline/resume) | `POST /api/v1/normalize/skills` | Saved in `skills` (`name`, `normalized_name`, `esco_code`) | `all-MiniLM-L6-v2` embeddings + RapidFuzz | `NormalizationResult` | Local `esco_skills.json` contains **only 36 skills** (+ 2 custom AI frameworks); `esco_uri` is never populated; `CandidateRanker` prioritizes method tier over score, so a fuzzy match (`0.85`) beats a `0.98` embedding match | **IMPLEMENTED** (Limited taxonomy scope) |
| **5. LangGraph JD Orchestration & Audit** | Run end-to-end JD pipeline with conditional LLM fallback and run logs | `url` or `pdf_path` | `PipelineService` creates `Job` & `ProcessingRun`, executes `workflow_graph.ainvoke()` across 8 nodes, logs `PipelineEvent` rows, returns `JobIntelligenceReport` | `InputSection.tsx`, `PipelineVisualizer.tsx` | `POST /api/v1/pipeline/run/*`, `GET /api/v1/pipeline/debug/{job_id}` | Writes `jobs`, `skills`, `job_skills`, `review_queue`, `processing_runs`, `pipeline_events` | Routes to `mistral_resolution_node` when `needs_mistral` is true | `JobIntelligenceReport` (or raw `PipelineState` on debug) | `PipelineVisualizer` progress is timer-simulated in the browser, not streamed from LangGraph; `JobRepository`/`SkillRepository` are bypassed by raw ORM queries in nodes | **IMPLEMENTED** |
| **6. Mistral Skill Fallback Resolution** | Suggest categories or canonical matches for flagged JD skills | Flagged skills (`confidence < 0.90` or `OUT_OF_TAXONOMY`) + raw JD text | `mistral_resolution_node` extracts snippet (`_get_skill_context`), builds prompt via `PromptBuilder`, calls `MistralClient.generate_structured()`, merges into `review_result` | None (internal to JD pipeline) | Triggered via `/api/v1/pipeline/run/*` | Stored inside `review_queue.flagged_reasons` and `processing_runs.pipeline_state` | `mistral-small-latest` (`AmbiguousSkillSchema`, `ReviewAssistanceSchema`) | Suggestions attached to `flagged_reasons` JSON | Suggestions are advisory only (never auto-update `Skill` or `JobSkill`); `candidates` passed to `build_ambiguous_skill_prompt` only contains 1 item (`normalized_skill` or `skill_name`); `taxonomy_disambiguation.md` prompt is unused | **IMPLEMENTED** |
| **7. Human-in-the-Loop Review Queue** | Queue flagged jobs and process approve/reject/correct decisions | `review_id`, `action`, `raw_skill`, `corrected_skill`, `esco_id`, `reviewer` | `ReviewService` orchestrates `ConfidenceEvaluator`, `OutOfTaxonomyDetector`, `ReviewQueueManager`, `ReviewDecisionService`, `AuditTrailSystem` | **None** (disconnected from frontend) | `GET /api/v1/reviews`, `GET /api/v1/reviews/{id}`, `POST /api/v1/reviews/{id}/approve\|reject\|correct` | Updates `review_queue`, `jobs`, `job_skills`, `skills`, inserts `audit_logs` | None | `list[ReviewItem]`, `ReviewItem`, `ReviewResult` | `GET /reviews/{id}` only returns `skills[0]`; `approve_skill()` returns `True` without changing any DB column; no frontend UI exists; `OutOfTaxonomyDetector` flags `langchain` even though `custom_taxonomy` maps it! | **PARTIALLY IMPLEMENTED** (Backend only, no UI) |
| **8. Resume Intelligence** | Parse candidate PDF into structured profile + normalized skills | Resume `.pdf` upload | `ResumeService` calls `ResumeParser` (`pdfminer.six`) → `ResumeExtractor` (`MistralClient`) → `SkillNormalizationService` | `InputSection.tsx` (Step 2), `ResultsDashboard.tsx` (`resume` tab) | `POST /api/v1/resume/analyze` (and `/resume/analyze`) | **None** (stateless) | `mistral-small-latest` + `all-MiniLM-L6-v2` | `ResumeIntelligenceReport` | Fails completely if `MISTRAL_API_KEY` is missing/invalid (no deterministic fallback); `ResultsDashboard` omits `skills`, `summary`, `achievements`, `publications`; `app/resume/normalization/` & `validators/` are empty | **IMPLEMENTED** |
| **9. Job–Resume Compatibility Engine** | Score candidate fit and identify skill/experience/education gaps & strengths | `ResumeIntelligenceReport` + `JobIntelligenceReport` (or PDF + Job ID/URL/PDF) | `CompatibilityService` delegates to `CompatibilityEngine.analyze()` | `InputSection.tsx` (Step 3), `ResultsDashboard.tsx` (`compatibility` tab) | `POST /api/v1/compatibility/analyze`, `/analyze-pdf`, `/analyze-url` (+ root `/compatibility/*`) | Reads `processing_runs.pipeline_state` for `/analyze-pdf` with `job_id`; writes nothing | None (100% deterministic math + substring matching) | `CompatibilityReport` | Bidirectional substring matching causes false positives (e.g., `"Go"` matches `"MongoDB"` or `"Django"`, `"R"` matches `"React"`); `analyze-pdf` & `analyze-url` are unused by frontend; `gap_analysis/` & `recommendations/` subdirs are empty | **IMPLEMENTED** |
| **10. Resume Optimization & ATS Recommendations** | Generate grounded ATS keyword advice, section improvements, readiness score, and tailored summary | `ResumeIntelligenceReport` + `JobIntelligenceReport` | `RecommendationService` runs `CompatibilityService` then calls `MistralClient.generate_structured()` with `prompts.py` | `ResultsDashboard.tsx` (`recommendations` tab & summary card) | `POST /api/v1/resume/recommendations` (+ root `/resume/recommendations`) | **None** (stateless) | `mistral-small-latest` (`MistralRecommendationsResponse`) | `ResumeOptimizationReport` | Recomputes compatibility redundantly; anti-fabrication depends purely on prompt instructions (no deterministic fact-checker verifies `tailored_summary` or suggestions) | **IMPLEMENTED** |
| **11. Model Context Protocol (MCP) Tools** | Expose pipeline operations as agent-callable tool contracts | Tool arguments dict | `BaseMCPTool` subclasses (`FetchJDTool`, `RunNERTool`, `LookupTaxonomyTool`, `SaveParsedJDTool`) and `MCPToolRegistry` | None | None | `SaveParsedJDTool` creates independent DB sessions | Delegates to underlying services | Dict payloads | Only `FetchJDTool` is called (directly in `fetch_jd_node`); `MCPToolRegistry` is never populated; no real MCP server/transport exists | **PLACEHOLDER** (for external MCP consumption) |
| **12. Health & Readiness Probes** | Kubernetes/service health checks | None | `liveness()` returns uptime; `readiness()` executes `SELECT 1` on `app.state.db_engine` | `ApiService.checkHealth()` calls wrong path `/health` (never invoked) | `GET /api/v1/health/live`, `GET /api/v1/health/ready` | `SELECT 1` connectivity check | None | JSON status | `Header.tsx` displays a static `"Pipeline Active"` badge without checking backend health | **IMPLEMENTED** |
| **13. Autonomous Resume Tailoring / LaTeX / PDF Export** | Rewrite resume in LaTeX and compile tailored PDF | — | — | — | — | — | — | — | Planned future Agentic AI extension; only JSON/CSV report export exists today | **NOT FOUND** |

---

## 5. AI, Machine Learning, and LLM Analysis

### 5.1 Component-by-Component AI Inventory

| Component | File & Symbol | Model / Algorithm | Call Site | Deterministic vs Probabilistic | Standalone vs Workflow | Error & Low-Confidence Handling |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **DeBERTa Token Classifier** | `app/extraction/models/deberta_loader.py` (`DebertaLoader`), `model_manager.py` (`ModelManager`), `skills_extractor.py` (`SkillsExtractor`) | `microsoft/deberta-v3-small` via HuggingFace `pipeline("ner", aggregation_strategy="simple")` | `SkillsExtractor._extract_from_line()` | Probabilistic (in fact, **untrained random head** on base DeBERTa!) | Inside `ExtractionService` (also called by `extract_node` and `RunNERTool`) | If model loading fails, `ModelManager._create_fallback_pipeline()` returns `[]`; `SkillsExtractor` filters `len(word) > 1 and score > 0.6` and swallows any exception in `try/except pass`. |
| **Skill Gazetteer** | `app/extraction/skills/skills_extractor.py` (`_GAZETTEER_SKILLS`) | Compiled regex patterns (`re.compile`) over 75 hardcoded skills | `SkillsExtractor._extract_from_line()` | **Deterministic** | Runs before DeBERTa NER on every line | Assigns fixed confidence `0.95`. |
| **Section / Noise / Requirement / Experience / Seniority Rules** | `app/preprocessing/*`, `app/extraction/*` | Regexes, keyword lexicons, RapidFuzz `token_sort_ratio` (`HeadingDetector`) | `SegmentationService`, `ExtractionService` | **Deterministic** | Conventional pipelines | Fallbacks to `SectionType.OTHER`, default `"Mid"` seniority (`0.4`), or `"Required"`/`"Optional"` (`0.7`). |
| **ESCO Embedding Matcher** | `app/normalization/taxonomy/taxonomy_repository.py`, `app/normalization/matchers/embedding_matcher.py` | `SentenceTransformer("all-MiniLM-L6-v2")` (384-dim dense embeddings + NumPy cosine similarity) | `SkillNormalizationService.normalize()` | Deterministic given fixed model weights (semantic similarity) | Step 4 of 4-matcher normalization cascade | Threshold `0.5`; avoids div-by-zero on zero norms; returns `[]` if matrix is empty. |
| **ESCO Exact / Alias / Fuzzy Matchers & Ranker** | `exact_matcher.py`, `alias_matcher.py`, `fuzzy_matcher.py`, `candidate_ranker.py` | Hash lookup + `rapidfuzz.fuzz.ratio` (threshold `85.0`) + priority sorting | `SkillNormalizationService.normalize()` | **Deterministic** | Steps 1–3 + ranking | If no candidate meets thresholds, returns `esco_id="unmapped", confidence=0.0, match_method="none"`. |
| **JD Fallback Skill Resolver (Mistral)** | `app/orchestration/nodes/mistral_resolution_node.py`, `app/orchestration/mistral/mistral_client.py` | `mistral-small-latest` (`response_format={"type": "json_object"}`) | `workflow_graph` when `review_router` returns `"mistral_resolution"` | **Probabilistic** | Conditional node inside LangGraph JD workflow | `MistralClient` retries 3 times with exponential backoff (`2s`, `4s`), `15s` timeout, `ResponseParser` validates JSON against `ReviewAssistanceSchema` / `AmbiguousSkillSchema`; node catches exceptions per-skill into `resolution_item["error"]`. |
| **Resume Structured Extractor (Mistral)** | `app/resume/extraction/extractor.py` (`ResumeExtractor`) | `mistral-small-latest` (`response_format={"type": "json_object"}`) | `ResumeService.analyze_resume()` | **Probabilistic** | Step 2 of linear 3-step `ResumeService` pipeline | Retries 3 times inside `MistralClient`; if it fails, `RuntimeError` propagates and `POST /resume/analyze` returns HTTP 500 (no deterministic fallback). |
| **Resume Optimization Advisor (Mistral)** | `app/recommendations/services/service.py`, `app/recommendations/prompts/prompts.py` | `mistral-small-latest` (`response_format={"type": "json_object"}`) | `RecommendationService.generate_recommendations()` | **Probabilistic** | Final step after `CompatibilityService` | Retries 3 times inside `MistralClient`; validates `MistralRecommendationsResponse` via Pydantic; exceptions return HTTP 500. |
| **Compatibility Scorer** | `app/compatibility/scoring/scoring.py` (`CompatibilityEngine`) | Weighted rule-based math + lowercase/substring matching | `CompatibilityService`, `RecommendationService` | **Deterministic** | Standalone service | Handles missing/zero experience or empty project/qualification lists with `0.0` or `100.0` defaults. |

### 5.2 Deep Dive: Mistral AI Integration

All three LLM features share `MistralClient` (`app/orchestration/mistral/mistral_client.py`):
- **SDK & Model:** Uses `from mistralai.client import Mistral` (`mistralai==2.4.9`), calling `await self.client.chat.complete_async(model="mistral-small-latest", messages=messages, response_format={"type": "json_object"}, timeout_ms=15000)`.
- **Prompt Construction:**
  1. **JD Fallback (`PromptBuilder` in `app/orchestration/mistral/prompt_builder.py`):** Loads `.md` templates from `app/orchestration/prompts/` (`ambiguous_skill_resolution.md` and `review_assistance.md`; `taxonomy_disambiguation.md` is implemented in `PromptBuilder` but never called). Appends `"Strictly output ONLY valid JSON..."`.
  2. **Resume Extraction (`app/resume/extraction/extractor.py`):** Uses inline `SYSTEM_PROMPT` instructing Mistral to act as a `"Resume Parser agent"`, extract exact facts without hallucinating, and follow a strict nested JSON schema template.
  3. **Recommendations (`app/recommendations/prompts/prompts.py`):** Uses inline `SYSTEM_PROMPT` + `USER_PROMPT_TEMPLATE` containing the full JSON dumps of `ResumeIntelligenceReport`, `JobIntelligenceReport`, and `CompatibilityReport`, instructing Mistral to act as an advisory ATS coach without fabricating facts.
- **Response Parsing (`ResponseParser.parse_and_validate`):** Strips markdown code fences (```` ``` ````), extracts `{...}` substrings if surrounded by text, runs `json.loads()`, validates via `schema.model_validate()`, and checks `0.0 <= confidence <= 1.0` if the schema has a `confidence` attribute.
- **Auditing:** `MistralClient` appends `MistralInvocationAudit` (prompt/completion/total tokens, latency, status) to an **in-memory** `self.audit_log` list on each instance—meaning audit records are **discarded when the `MistralClient` instance is garbage-collected** and never persisted to PostgreSQL.

### 5.3 Deep Dive: LangGraph Orchestration

`app/orchestration/graph/pipeline_graph.py` builds the **only** LangGraph graph (`workflow_graph = build_pipeline_graph().compile()`):
- **State (`PipelineState`):** `job_source`, `raw_document`, `segmented_document`, `extraction_result`, `normalization_result`, `review_result`, `mistral_result`, `db` (live `AsyncSession`), `persistence_result`, `errors` (`Annotated[List[str], append_list]`), `execution_metadata` (`Annotated[Dict[str, Any], update_dict]`).
- **Nodes (8):** `fetch` → `segment` → `extract` → `normalize` → `review_eval` → *(conditional)* → `mistral_resolution` → `review_queue` → `persistence` → `END`.
- **Conditional Edge (`review_router` in `app/orchestration/routing/router.py`):** Checks `state.get("review_result", {}).get("needs_mistral", False)`. Routes to `"mistral_resolution"` if `True`, `"persistence"` if `False`.
- **Checkpointing:** **None.** `compile()` is called with no checkpointer (`MemorySaver` / `PostgresSaver`), so LangGraph cannot pause/interrupt for human review mid-graph and resume later; instead, it finishes execution and writes a `ReviewQueue` row to PostgreSQL for asynchronous REST review.

### 5.4 Critical Distinction: Simple Model Calls vs Pipelines vs Workflows vs Genuine Agents

To design an authentic **Agentic AI** extension, it is vital to accurately classify what exists today:

| Classification | What It Means | Components in This Repository |
| :--- | :--- | :--- |
| **Conventional Deterministic Pipelines** | Fixed algorithmic steps (regex, heuristics, weighted formulas, similarity lookups) with zero autonomous reasoning | `Ingestion`, `SegmentationService`, `ExperienceExtractor`, `SeniorityExtractor`, `RequirementClassifier`, `SkillNormalizationService`, `CompatibilityEngine`, `ConfidenceEvaluator`, `ReviewService`. |
| **Single-Shot Structured LLM Calls** | Stateless request/response prompt to an LLM returning JSON validated by Pydantic—no tool use, no planning loop, no self-correction | `ResumeExtractor.extract()` (1 Mistral call), `RecommendationService.generate_recommendations()` (1 Mistral call). Calling the system prompt `"Resume Parser agent"` does **not** make it an agent. |
| **Deterministic Stateful Workflow (DAG)** | A graph orchestrating fixed steps with one rule-based conditional branch | `workflow_graph` in `app/orchestration/graph/pipeline_graph.py`. Even though it uses LangGraph, nodes execute in a fixed DAG (`review_router` only checks a boolean flag `needs_mistral`), there are no cycles, no dynamic tool selection by an LLM, and no reflection/retry loops driven by agent reasoning. |
| **Genuine Agentic Behaviour** | Goal-directed system capable of planning, selecting tools, observing tool outputs, iterating/reflecting/self-correcting against constraints, and escalating to humans | **None currently implemented.** (Even `MCPToolRegistry`—which would enable LLM tool-calling—is unattached to any LLM or agent loop.) |

---

## 6. API and Database Documentation

### 6.1 Implemented API Endpoints

**Authentication & Authorization:** **None.** No API keys, JWT, OAuth, or RBAC middleware exist on any endpoint.
**Duplicate Router Mounting Note:** In `app/main.py` (lines 76–83) and `app/api/v1/router.py` (lines 26–32), `resume_router`, `compatibility_router`, and `recommendations_router` are registered **both** under `/api/v1/*` and at the root (`/resume/*`, `/compatibility/*`).

| Method | URL Path(s) | Purpose | Request Schema / Inputs | Response Schema | Service / Handler | Error Responses |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health/live` | Liveness probe | None | `{status, app, version, uptime_seconds}` | `health.liveness` | `200` always |
| `GET` | `/api/v1/health/ready` | Readiness probe (runs `SELECT 1`) | None | `{status, checks: {database}}` | `health.readiness` | `503` if DB unreachable/uninitialized |
| `POST` | `/api/v1/preprocess/segment` | Clean, filter noise, and segment JD text | `RawDocument` (`raw_text`, `source_type?`, `source_url?`) | `SegmentationResult` | `SegmentationService.segment` | `422` if `success=False` or validation fails |
| `POST` | `/api/v1/extract` | Extract skills, experience, seniority, reqs | `ExtractionRequest` (`segmented_document: dict[str, list[str]]`) | `ExtractionResult` | `ExtractionService.extract` | `422` if `success=False` |
| `POST` | `/api/v1/normalize/skills` | Normalize raw skill strings to ESCO | `NormalizationRequest` (`skills: list[str]`) | `NormalizationResult` | `SkillNormalizationService.normalize` | `422` on schema error |
| `POST` | `/api/v1/pipeline/run/url` | Run full LangGraph JD pipeline on URL | `PipelineUrlRequest` (`url: str`) | `JobIntelligenceReport` | `PipelineService.run_pipeline` + `ResponseBuilder` | `400` if `errors` and no `raw_document` |
| `POST` | `/api/v1/pipeline/run/pdf` | Run full LangGraph JD pipeline on local PDF path | `PipelinePdfRequest` (`pdf_path: str`) | `JobIntelligenceReport` | `PipelineService.run_pipeline` + `ResponseBuilder` | `400` if `errors` and no `raw_document` |
| `POST` | `/api/v1/pipeline/run/upload` | Upload JD PDF and run LangGraph pipeline | `multipart/form-data` (`file: UploadFile`) | `JobIntelligenceReport` | `PipelineService.run_pipeline` + `ResponseBuilder` | `400` (non-PDF or pipeline fail), `500` (file save fail) |
| `GET` | `/api/v1/pipeline/debug/{job_id}` | Fetch persisted `PipelineState` JSON | Path `job_id: str` (UUID) | Raw `dict[str, Any]` | Queries `ProcessingRun` | `400` (bad UUID), `404` (run or state missing) |
| `GET` | `/api/v1/reviews` | List review queue items (flattens skills array) | Query `status?`, `limit` (1–100), `offset` (≥0) | `list[ReviewItem]` | Direct SQLAlchemy `ReviewQueue` query | `422` on invalid query params |
| `GET` | `/api/v1/reviews/{id}` | Get single review queue item (first skill only) | Path `id: UUID` | `ReviewItem` | Direct `db.get(ReviewQueue, id)` | `404` if not found |
| `POST` | `/api/v1/reviews/{id}/approve` | Approve flagged skill | Path `id: UUID`; Query `raw_skill`, `reviewer?` | `ReviewResult` | `ReviewService.submit_decision` | `400` if review/skill not found or fails |
| `POST` | `/api/v1/reviews/{id}/reject` | Reject & delete `JobSkill` link | Path `id: UUID`; Query `raw_skill`, `reviewer?` | `ReviewResult` | `ReviewService.submit_decision` | `400` if review/skill not found or fails |
| `POST` | `/api/v1/reviews/{id}/correct` | Override skill mapping in `JobSkill`/`Skill` | Path `id: UUID`; Query `raw_skill`, `corrected_skill`, `esco_id?`, `reviewer?` | `ReviewResult` | `ReviewService.submit_decision` | `400` if invalid/missing |
| `POST` | `/api/v1/resume/analyze` & `/resume/analyze` | Upload and parse resume PDF | `multipart/form-data` (`file: UploadFile`) | `ResumeIntelligenceReport` | `ResumeService.analyze_resume` | `400` (non-PDF), `500` (parse/LLM failure) |
| `POST` | `/api/v1/compatibility/analyze` & `/compatibility/analyze` | Compare pre-parsed Resume & Job reports | `DirectCompatibilityRequest` (`resume`, `job`) | `CompatibilityReport` | `CompatibilityService.analyze_compatibility` | `500` on unexpected error |
| `POST` | `/api/v1/compatibility/analyze-pdf` & `/compatibility/analyze-pdf` | Compare resume PDF vs `job_id` or `job_file` | `multipart/form-data` (`resume_file`, `job_id?`, `job_file?`) | `CompatibilityReport` | `CompatibilityService.analyze_compatibility_by_job_id` / `by_job_pdf` | `400` (non-PDF or missing target), `500` (wraps `FileNotFoundError`/`ValueError` as 500!) |
| `POST` | `/api/v1/compatibility/analyze-url` & `/compatibility/analyze-url` | Compare resume PDF vs JD URL | `multipart/form-data` (`resume_file`, `job_url`) | `CompatibilityReport` | `CompatibilityService.analyze_compatibility_by_job_url` | `400` (non-PDF), `500` on failure |
| `POST` | `/api/v1/resume/recommendations` & `/resume/recommendations` | Generate ATS & resume improvement advice | `DirectCompatibilityRequest` (`resume`, `job`) | `ResumeOptimizationReport` | `RecommendationService.generate_recommendations` | `500` on failure |

### 6.2 Database Schema & Data Persistence (`app/models/models.py`)

PostgreSQL stores **only Job Intelligence, Skill Taxonomy, Pipeline Runs/Events, Review Queue, and Audit Logs** via 7 tables:

```mermaid
erDiagram
    JOBS ||--o{ JOB_SKILLS : "has"
    SKILLS ||--o{ JOB_SKILLS : "referenced_by"
    JOBS ||--o| REVIEW_QUEUE : "may_have"
    JOBS ||--o{ PROCESSING_RUNS : "executed_in"
    JOBS ||--o{ AUDIT_LOGS : "audited_by"
    PROCESSING_RUNS ||--o{ PIPELINE_EVENTS : "logs"

    JOBS {
        UUID id PK
        string title
        string company
        string location
        string seniority
        text source_url
        text raw_text
        enum status "pending|processing|completed|failed|review_required"
        bool review_required
        float experience_min
        float experience_max
        float confidence_score
        datetime created_at
        datetime updated_at
    }
    SKILLS {
        UUID id PK
        string name UK
        string normalized_name
        string esco_code
        text esco_uri
        string category
        datetime created_at
    }
    JOB_SKILLS {
        UUID id PK
        UUID job_id FK
        UUID skill_id FK
        enum requirement_type "must_have|preferred|optional"
        float confidence_score
        datetime created_at
    }
    REVIEW_QUEUE {
        UUID id PK
        UUID job_id FK "unique"
        enum status "pending|in_review|approved|rejected|corrected"
        text flagged_reasons "JSON string"
        string reviewed_by
        datetime reviewed_at
        datetime created_at
    }
    PROCESSING_RUNS {
        UUID id PK
        UUID job_id FK
        string status
        text error_message
        float duration_ms
        datetime started_at
        datetime completed_at
        json pipeline_state "Added in migration 91c8b91e6e90"
    }
    PIPELINE_EVENTS {
        UUID id PK
        UUID run_id FK
        string node_name
        string status
        float duration_ms
        text error_message
        datetime timestamp
    }
    AUDIT_LOGS {
        UUID id PK
        UUID job_id FK
        string action
        string actor
        text details "JSON string"
        datetime timestamp
    }
```

#### Storage Lifecycle of Uploaded Documents & Analysis Results
- **Job PDFs (`/pipeline/run/upload`):** Written to `uploads/<uuid>.pdf` and **never deleted**. Parsed `raw_text`, extracted metadata, and full `PipelineState` JSON are stored in `jobs` and `processing_runs`.
- **Resume PDFs (`/resume/analyze`, `/compatibility/analyze-*`):** Written temporarily to `uploads/resumes/<uuid>.pdf` or `uploads/compatibility/resume_<uuid>.pdf` and **deleted in `finally:` blocks**. **Neither the raw resume nor `ResumeIntelligenceReport`, `CompatibilityReport`, nor `ResumeOptimizationReport` is stored in PostgreSQL.**
- **Client-side Persistence:** `ResultsDashboard.tsx` saves up to 10 summary entries (`jobTitle`, `company`, `candidateName`, `score`, `readiness`, `date`) in browser `localStorage` under key `jd_parser_history`.

---

## 7. Frontend and User Experience

### 7.1 Pages, Routes & Layout

- **Single Route (`/`):** `frontend/src/app/page.tsx` wrapped in `RootLayout` (`layout.tsx`) and `Providers` (`providers.tsx`, initializing TanStack `QueryClient`). There are **no secondary Next.js routes** (no `/reviews`, `/history`, `/resumes`, etc.).
- **Visual Design System (`globals.css`):** Dark-first (`#09090B` background, `#111113` glassmorphic cards with `backdrop-filter: blur(12px)`, `#00E5FF` cyan primary accent, `#8B5CF6` violet secondary accent, `#10B981` success, `#F59E0B` warning, `#EF4444` error, subtle `40px` CSS grid overlay `.grid-bg`, Geist Sans & Geist Mono fonts).

### 7.2 Component Breakdown

1. **`Header.tsx`:** Sticky glassmorphic top bar with smooth-scroll anchor links (`Analyze`, `Features`, `Documentation`) and a **hardcoded** green `"Pipeline Active"` badge (does not call the backend).
2. **`Hero.tsx`:** Framer Motion animated headline, badge, and `"Get Started"` smooth-scroll button.
3. **`InputSection.tsx`:**
   - 3-step wizard (`1. Job Description` → `2. Resume PDF` → `3. Run Matcher`).
   - Step 1 toggles between `Job URL` text input (`http(s)://` validation) and `Job PDF File` drag-and-drop/browse (`.pdf` check; **simulates** a 0–100% upload bar via `setInterval(..., 100)` before any HTTP request is made).
   - Step 2 accepts Resume `.pdf` with the same simulated progress bar.
   - Step 3 triggers `handleRunAnalysis()`, calling `ApiService.analyzeUrl/analyzeFile` → `ApiService.analyzeResume` → `ApiService.analyzeCompatibility` → `ApiService.getRecommendations` sequentially while running `simulatePipelineStages()` on fixed timers (`1s`, `2.5s`, `4.5s`, `6s`, `8s`, `10s`).
4. **`PipelineVisualizer.tsx`:** Visible when `isAnalyzing || error`. Displays 7 stage icons (`Ingestion`, `Segmentation`, `Extraction`, `Normalization`, `Compatibility`, `Recommendations`, `Final Report`) and a live console-like log box. Labels itself `"LangGraph Executor: state_graph_flow_v2"` / `"Orchestrating agent workflows..."`, though progress states are driven by client-side timers and sequential REST calls.
5. **`ResultsDashboard.tsx`:** Visible once `recommendationReport`, `jobReport`, and `resumeReport` are all populated.
   - **Exports:** Copy JSON to clipboard, download `.json`, download `.csv`.
   - **5 Tabs:**
     - `Compatibility Analysis`: Compatibility score ring, `tailored_summary` card, matched/missing skills tags, strengths checklist, critical gaps list.
     - `ATS & Improvement advice`: Application Readiness % ring, ATS Keyword Gap list (`MISSING` / `LOW_COVERAGE`), Section-Level Resume Improvements grid.
     - `Job Intelligence`: Title, Company, Location, Seniority, Experience min–max, Responsibilities timeline, Qualifications timeline.
     - `Resume Intelligence`: Candidate Name, Experience Years, Certifications, Education History, Work Experience timeline, Notable Projects cards.
     - `Analytics`: 3 Recharts charts (`BarChart` for skill counts, `RadarChart` for 5-axis coverage, `AreaChart` for overall/keyword/readiness scores).
   - **History Grid:** Renders up to 10 past entries from `localStorage` (display-only cards).
6. **`Footer.tsx`:** Static branding and tech-stack badges (`PostgreSQL + Alembic`, `LangGraph Orchestrator`, `Mistral-Small-Latest`).

### 7.3 Disconnected / Incomplete Frontend Areas

- **`ApiService.checkHealth()`** (`frontend/src/services/api.ts` line 120) calls `GET ${API_BASE_URL}/health`, which **does not exist** (`/api/v1/health/live` and `/ready` exist instead), and the method is never called anywhere.
- **Omitted Backend Data in `ResultsDashboard.tsx`:**
  - `jobReport.skills` (`required`, `preferred`, `normalized`), `jobReport.technology_stack`, `jobReport.education_requirements`, and `jobReport.review_summary` are never rendered in the `Job Intelligence` tab.
  - `resumeReport.skills`, `resumeReport.candidate_profile.summary`, `achievements`, and `publications` are never rendered in the `Resume Intelligence` tab.
  - `compatibilityReport.experience_match`, `education_match`, `skill_match.additional`, `moderate_gaps`, and `minor_gaps` are never rendered.
- **Unused State:** `responsibilitiesExpanded` and `qualificationsExpanded` in `ResultsDashboard.tsx` are declared but unused.
- **Missing Backend Views:** No UI exists for Human-in-the-Loop Review (`/api/v1/reviews/*`), Pipeline Debug (`/api/v1/pipeline/debug/{job_id}`), or compatibility-by-Job-ID (`/api/v1/compatibility/analyze-pdf`).

---

## 8. Current Limitations and Technical Debt

### 8.1 Technical Debt & Risk Register

| Severity | Finding | Location & Evidence | Impact | Recommended Improvement |
| :--- | :--- | :--- | :--- | :--- |
| **Critical** | **Un-fine-tuned DeBERTa NER head** | `app/extraction/models/deberta_loader.py` lines 9, 26–27 | `AutoModelForTokenClassification.from_pretrained("microsoft/deberta-v3-small")` initializes a **random classification head** (`LABEL_0`/`LABEL_1`). Any random token scoring `> 0.6` is emitted as a skill (`SkillsExtractor`), polluting normalization and review queues. | Either fine-tune/load an actual skill-NER checkpoint, or disable the DeBERTa branch until a trained model is supplied. |
| **Critical** | **No Resume/Compatibility/Recommendation persistence** | `app/models/models.py`, `resume_api.py`, `compatibility_api.py`, `recommendations_api.py` | Candidate profiles, tailored versions, and match reports vanish on page refresh; impossible to support version history, multi-turn editing, or resume tailoring workflows cleanly. | Add `resumes`, `compatibility_reports`, and `tailored_resumes` tables via Alembic migration. |
| **Critical** | **No authentication, authorization, or file-path/SSRF guards** | All endpoints in `app/api/v1/endpoints/*`; `pipeline.py` `/run/pdf`; `fetch_jd.py` | Anyone can read arbitrary local PDF paths via `POST /api/v1/pipeline/run/pdf`, fetch internal URLs (SSRF), or mutate `/api/v1/reviews/*` without authentication. | Add auth (JWT/API key), disable or sandbox local `pdf_path` in API endpoints, enforce upload size limits, and validate external URLs against private IP ranges. |
| **High** | **Severe ESCO taxonomy bottleneck (36 skills)** | `app/normalization/taxonomy/esco_skills.json` (36 items) + `data/custom_taxonomy/ai_frameworks.json` (2 items) | Most real-world tech stacks (e.g., Next.js, Tailwind, Kafka, Terraform, FastAPI, LangGraph, Pandas) are missing from `esco_skills.json`, forcing either false embedding matches (≥ 0.50 cosine similarity) or `OUT_OF_TAXONOMY` escalations. | Load the full ESCO skills CSV/JSON dataset and expand `custom_taxonomy` for modern software/AI skills. |
| **High** | **False-positive substring matching in `CompatibilityEngine`** | `app/compatibility/scoring/scoring.py` lines 97–99, 113–115 | `s_lower in cs or cs in s_lower` means `"Go"` matches `"MongoDB"` / `"Django"`, `"R"` matches `"React"` / `"Docker"`, `"Java"` matches `"JavaScript"`. | Match on `esco_id` first, then exact normalized token/boundary match; never raw substring match short tokens. |
| **High** | **Hardcoded `MUST_HAVE` on all persisted `JobSkill` rows** | `app/orchestration/nodes/persistence_node.py` line 120 | Even preferred/nice-to-have skills are persisted in PostgreSQL as `RequirementType.MUST_HAVE`. | Propagate skill `section` / `RequirementClassifier` output through `extract_node` → `normalize_node` → `persistence_node`. |
| **High** | **Contradictory `OutOfTaxonomyDetector` vs `CustomTaxonomyLoader`** | `app/review/evaluators/out_of_taxonomy.py` vs `data/custom_taxonomy/ai_frameworks.json` | `OutOfTaxonomyDetector` hardcodes `"langchain"` and `"crewai"` in `known_gaps`, flagging them as `OUT_OF_TAXONOMY` even after `CustomTaxonomyLoader` maps them to `custom_langchain` / `custom_crewai`. | Only flag `unmapped` or check against loaded taxonomy rather than a hardcoded list. |
| **High** | **Redundant & disconnected frontend/backend orchestration** | `InputSection.tsx`, `RecommendationService.generate_recommendations()` | Browser fakes middle progress steps with `setTimeout`; `RecommendationService` runs `CompatibilityEngine` a second time; `checkHealth()` points to non-existent `/api/v1/health`. | Unify multi-step analysis or expose real SSE/WebSocket progress events; pass `CompatibilityReport` or run compatibility once; fix health URL. |
| **High** | **Mistral single-point-of-failure in Resume & Recommendations** | `ResumeExtractor`, `RecommendationService`, `MistralClient` | Missing/invalid `MISTRAL_API_KEY` or JSON schema drift causes HTTP 500 with zero fallback; `MistralClient.audit_log` is in-memory only and lost after each request. | Persist LLM audit logs to DB; add deterministic regex/layout fallback for resume parsing; add schema repair/retry prompts. |
| **Medium** | **Placeholder Docker configuration** | `Dockerfile` (7 lines), `docker-compose.yml` | `docker compose up --build` cannot run the FastAPI app or Next.js frontend. | Author proper multi-stage `Dockerfile`s for backend (with Playwright/TeX if needed) and frontend. |
| **Medium** | **No integration tests & heavily mocked unit tests; slow test collection** | `tests/integration/` missing; `tests/unit/` (280 tests collected in 50.2s) | CI `integration-test` job passes only via `continue-on-error: true`; importing `pipeline_graph` triggers side-effect file writes (`docs/graphs/pipeline_flow.md`) and `SentenceTransformer` / PyTorch overhead; `black --check app/` currently fails on `app/ingestion/fetchers/playwright_fetcher.py`. | Remove import-time file writes from `pipeline_graph.py`; lazy-load `TaxonomyRepository` on first query instead of `__init__`; add real PostgreSQL integration tests; run `black`. |
| **Medium** | **Unbounded disk growth & unvalidated uploads** | `app/api/v1/endpoints/pipeline.py` lines 86–105 | Uploaded JD PDFs remain in `uploads/` indefinitely; no max file-size enforcement beyond client label (`"up to 10MB"`). | Clean up or move JD PDFs to managed object storage; enforce server-side byte limits. |
| **Medium** | **Duplicate routes & dead code** | `app/main.py` vs `app/api/v1/router.py`; empty subpackages; `mcp` wrappers | `resume`, `compatibility`, and `recommendations` routes are exposed twice; 7+ empty directories clutter the tree; `MCPToolRegistry` is unused; `JobRepository`/`SkillRepository` are largely unused by `persistence_node`. | Consolidate routes under `/api/v1`, remove empty scaffold folders or implement them, and reuse repositories consistently. |
| **Low** | **Code quality & minor logic issues** | `CandidateRanker`, `ExperienceExtractor`, `ReviewQueue`, `db.merge` | `CandidateRanker` prioritizes `fuzzy` over higher-scoring `embedding` matches; `ExperienceExtractor` stops at first line hit; `GET /reviews/{id}` drops all skills after index `0`; `approve_skill()` is a no-op; `ReviewQueue` uses `datetime.utcnow()` (naive UTC) with timezone-aware columns; `PersistenceNode` uses `db.merge` on a new `Job` row created in `PipelineService`. | Fix `GET /reviews/{id}` to return all flagged skills, persist approval metadata per skill, use `datetime.now(timezone.utc)`, and unify DB writes. |

### 8.2 Verified Verification Tool Output (Observed Directly)

During this audit, the following read-only checks were executed inside `JD Parser/`:
- `.\.venv\Scripts\ruff.exe check app/` → **Passed** (`All checks passed!`, exit code 0).
- `.\.venv\Scripts\black.exe --check app/` → **Failed** (exit code 1): `would reformat app/ingestion/fetchers/playwright_fetcher.py` (`177 files would be left unchanged`).
- `.\.venv\Scripts\mypy.exe app/` → **Passed** (`Success: no issues found in 178 source files`, exit code 0).
- `.\.venv\Scripts\pytest.exe tests/unit/ --collect-only -q` → **280 tests collected in 50.20s**.
- `tests/integration/` → **Does not exist** (`Test-Path` returned `False`).

### 8.3 Major Documentation vs Code Discrepancies

1. **`README.md` §3 & §6 vs Code:** Claims `BeautifulSoup4` and `PyPDF2` for ingestion and "layout-aware PDF parsers, regex heuristics" for resume parsing. Actual code uses `trafilatura` (optional `bs4` fallback not in dependencies) and `pdfminer.six` + Mistral LLM (`ResumeExtractor`).
2. **`README.md` §7.2 & §12.1 vs Code:** Claims a LangGraph "Compatibility & Recommendation Graph" and vector-space cosine similarity compatibility scoring (`40/30/15/15` weights) with an `application_readiness_score` field inside compatibility. Actual code has **no** compatibility LangGraph and uses deterministic `50/25/10/10/5` weights with substring matching.
3. **`README.md` §14, §16, §17, §19, §20 vs Code:** Claims Next.js 15 (actually `16.2.9`), a Human Review Dashboard UI (none exists), working Docker Compose for backend+db+frontend (`Dockerfile` is a stub, no frontend service), integration tests (`tests/integration/` missing), and `docs/screenshots/*.png` (folder missing).
4. **`intent_matrix_results.md` / `CHANGELOG.md` vs Current State:** Claims Black passes cleanly (`black --check app/` currently fails on `playwright_fetcher.py`) and calls `test_langgraph_e2e.py` an E2E integration test even though all 6 LangGraph nodes and DB session are mocked.

---

## 9. Proposed Agentic AI Extension: Autonomous Resume Tailoring

### 9.1 Architectural Feasibility Assessment of the 6-Agent Proposal

The prompt proposes six conceptual agents for **Job Description-Aware Autonomous Resume Tailoring**:
1. Job Description Intelligence Agent
2. Candidate Profile Intelligence Agent
3. Skill Gap and Matching Agent
4. Resume Strategy Agent
5. Resume Generation Agent
6. Resume Quality Assurance Agent

**Core Architectural Verdict:** Implementing **six separate LLM agents** would be classic over-engineering. Agents 1, 2, and 3 perform extraction, normalization, and deterministic comparison—tasks where autonomous LLM planning adds latency, cost, and hallucination risk without benefit.

Instead, the **smallest sensible, genuinely agentic architecture** combines **existing deterministic/structured pipelines as Tools** with **3 specialized LLM Agents** orchestrated inside a **LangGraph stateful workflow with reflection loops and Human-in-the-Loop (HITL) interrupts**:

| Proposed Concept | Recommended Form | Reuses Existing Code? | Justification |
| :--- | :--- | :--- | :--- |
| **Agent 1: JD Intelligence** | **Deterministic Service / Tool** (`run_jd_intelligence_tool`) | **Yes (100%)** — wraps existing `workflow_graph` / `PipelineService` + `ResponseBuilder` | JD parsing is already a fast, repeatable, database-backed LangGraph pipeline. No autonomous multi-step reasoning is needed (optional lightweight LLM metadata enrichment for missing `title`/`company` can be a single structured call inside `fetch`/`extract`). |
| **Agent 2: Candidate Profile Intelligence** | **Deterministic + Single-Call Extractor Tool** (`parse_candidate_resume_tool`) | **Yes (95%)** — wraps `ResumeService` (`ResumeParser` + `ResumeExtractor` + `SkillNormalizationService`), enhanced to preserve raw verbatim bullet lines & source IDs | Parsing a fixed PDF into JSON is a structured extraction problem, not an agentic planning loop. Preserving exact original text spans/bullet IDs enables downstream grounding checks. |
| **Agent 3: Skill Gap & Matching** | **Deterministic Tool** (`compute_compatibility_tool`) | **Yes (90%)** — wraps `CompatibilityEngine` (after fixing substring bugs to use `esco_id` + token-boundary matching) | Scoring overlap, experience math, and degree tiers must be deterministic and reproducible, not probabilistic LLM guesses. |
| **Agent 4: Resume Strategy Agent** | **Genuine AI Agent (Agent 1: Strategist / Planner)** | **Partial** — replaces/upgrades `RecommendationService` | **Genuinely agentic:** Must weigh tradeoffs (e.g., 1-page space budget vs coverage, which projects to promote, which bullets to rephrase vs drop, and whether to ask the user clarifying questions about unmentioned/implied skills via HITL). |
| **Agent 5: Resume Generation Agent** | **Genuine AI Agent (Agent 2: LaTeX Tailoring Writer)** + **Deterministic LaTeX Compiler Tool** | **New** (`app/tailoring/`) + `MistralClient` (or stronger coding/reasoning model) | **Genuinely agentic:** Must rewrite/reorder *only* approved source facts into structured section payloads, render into an approved Jinja2/LaTeX template, invoke a deterministic `compile_latex_tool` (`pdflatex`/`tectonic`), inspect compiler errors if compilation fails, and self-correct LaTeX escaping/overflow. |
| **Agent 6: Resume Quality Assurance Agent** | **Hybrid: Deterministic Fact & Format Verifier + AI Critic Agent (Agent 3: QA Auditor)** | **New** (`app/tailoring/qa/`) | **Genuinely agentic reflection:** Deterministic checks verify LaTeX syntax, PDF page count, keyword coverage, entity/date/company/title preservation; the LLM Critic checks semantic faithfulness (detecting subtle claim inflation, e.g., `"used Docker"` → `"architected enterprise Kubernetes clusters"`) and routes back to the Writer Agent with structured critique until `PASS` or retry limit. |

### 9.2 Detailed Answers to Design Questions

1. **Should these agents be orchestrated using LangGraph?**
   **Yes.** Unlike the current linear JD graph, Resume Tailoring inherently requires **cycles (reflection/self-correction loops)**, **conditional routing** (compile failure → fix LaTeX; QA failure → revise content; missing user confirmation → pause), **shared typed state**, and **persistent checkpointing** (`langgraph-checkpoint-postgres`, already compatible with `langgraph==1.2.4` and `psycopg==3.3.4` in `requirements.txt`) for Human-in-the-Loop approval.

2. **What should the shared LangGraph `TailoringState` contain?**
   - `session_id: str`, `resume_id: str`, `job_id: str`, `version_number: int`
   - `raw_resume_text: str` and `immutable_resume_facts: ResumeIntelligenceReport` (read-only ground truth with assigned `fact_id`s on every role, degree, project, skill, certification)
   - `job_report: JobIntelligenceReport` and `compatibility_report: CompatibilityReport`
   - `tailoring_strategy: TailoringPlan` (selected sections, prioritized projects/bullets, approved keyword targets, rationale)
   - `user_clarifications: dict[str, str]` (explicitly confirmed facts provided by user during HITL, e.g., confirming whether they used FastAPI in a Python project)
   - `human_strategy_approved: bool`
   - `tailored_content: TailoredResumePayload` (each rewritten bullet carries `source_fact_ids: list[str]`)
   - `latex_source: str`, `compile_status: Literal["pending", "success", "failed"]`, `compile_errors: list[str]`, `page_count: int`
   - `qa_report: QAAuditReport` (`passed: bool`, `unsupported_claims: list[str]`, `formatting_issues: list[str]`, `keyword_coverage: float`, `revision_instructions: str`)
   - `revision_count: int`, `max_revisions: int` (e.g., `3`), `pdf_artifact_path: str | None`, `errors: Annotated[list[str], append_list]`

3. **What tools should each agent be allowed to access (Least Privilege)?**
   - **Ingestion/Analysis Stage (Deterministic Nodes):** `fetch_jd_tool`, `parse_resume_tool`, `normalize_skills_tool`, `compute_compatibility_tool`. (No write access to final artifacts.)
   - **Strategist Agent:** Read-only access to `immutable_resume_facts`, `job_report`, `compatibility_report`; optional `lookup_taxonomy` tool; `request_user_clarification` (triggers HITL). Cannot write LaTeX or alter `immutable_resume_facts`.
   - **Writer Agent:** Read access to `immutable_resume_facts`, `tailoring_strategy`, `user_clarifications`, `qa_report`; access to `render_latex_template_tool` (strictly escapes `& % $ # _ { } ~ ^ \` before Jinja rendering) and `compile_latex_tool` (runs `tectonic` or `pdflatex` in an isolated temp sandbox with `-no-shell-escape`).
   - **QA Auditor Agent:** Read-only access to `immutable_resume_facts`, `user_clarifications`, `tailored_content`, `job_report`, `latex_source`, and `inspect_pdf_layout_tool` (uses `PyMuPDF`/`fitz`—already in `requirements.txt`!—to verify page count, text extraction, and absence of rendering errors). Cannot rewrite content directly; only emits pass/fail + structured feedback.

4. **Where should Human-in-the-Loop (HITL) approval be required?**
   - **Checkpoint 1 (Pre-Generation — Strategy & Gap Clarification):** After the Strategist Agent proposes which experiences/projects to emphasize or condense and flags *"adjacent skills"* (e.g., JD wants `FastAPI`, candidate has `Flask` + `Python`), LangGraph pauses via `interrupt()`. The user confirms/rejects strategy edits and answers any factual clarifications (never allowing the LLM to assume unverified skills).
   - **Checkpoint 2 (Post-QA — Final Diff & PDF Review):** Before marking a tailored version as final/exported, the UI shows a **side-by-side diff** (original bullet vs tailored bullet, linked to `source_fact_ids`), QA verification badge, and embedded PDF preview for final user sign-off.

5. **How should errors and agent retries work?**
   - **Infrastructure/API errors (Mistral timeouts, 429s):** Handled inside `MistralClient` (existing exponential backoff) + LangGraph node-level retry policies.
   - **Schema/JSON validation failures:** `ResponseParser` error fed back to the agent as a repair prompt (up to 2 attempts) before failing gracefully.
   - **LaTeX compilation errors:** Captured `stderr`/log from `pdflatex`/`tectonic` routed back to the Writer Agent (up to `max_revisions = 3`) to fix unescaped characters, mismatched braces, or overfull boxes.
   - **QA hallucination / claim-inflation failure:** Routed back to the Writer Agent with the exact offending sentence and `revision_instructions`; if `revision_count >= max_revisions`, halt and escalate to the user rather than silently emitting an unverified PDF.

6. **How should the generated LaTeX be validated?**
   1. **Template-First Architecture (Crucial):** Never let the LLM write raw LaTeX preamble/document structure from scratch. Have the Writer Agent output a **strict JSON schema** (`TailoredResumePayload`), pass it through a deterministic **LaTeX Escaper** (escaping `\`, `&`, `%`, `$`, `#`, `_`, `{`, `}`, `~`, `^`), and render it into a vetted Jinja2 `.tex` template (using `Jinja2==3.1.6`, already installed in `requirements.txt`!).
   2. **Static Security Check:** Reject any `\write18`, `\input{/`, `\include{`, or raw file-I/O commands to prevent LaTeX injection.
   3. **Compiler Validation:** Run `tectonic` or `pdflatex -interaction=nonstopmode -halt-on-error -no-shell-escape` and check exit code `0`.
   4. **PDF Layout Validation:** Inspect compiled PDF with `PyMuPDF` (`fitz`) to verify page count (e.g., `<= 2` pages or matches target `1` page) and non-empty extracted text.

7. **How should PDF compilation work?**
   - Prefer **`tectonic`** (single binary, fast, self-contained TeX Live subset, zero massive 4GB TeX installation) or **`texlive-latex-base` + `texlive-latex-extra`** inside a dedicated Docker worker container.
   - Execute compilation inside an isolated per-run temporary directory (`tempfile.TemporaryDirectory`) with `-no-shell-escape`, a strict execution timeout (e.g., 15 seconds), and copy the resulting `.pdf` + `.tex` to versioned artifact storage.

8. **How should the system prevent fabricated resume information (Anti-Hallucination Guardrails)?**
   1. **Fact-ID Provenance Tracking:** Assign immutable IDs (`exp_1_b2`, `proj_2`, `edu_1`, `skill_3`) during parsing. Every rewritten bullet emitted by the Writer Agent must cite `source_fact_ids`, and bullets without valid IDs are rejected deterministically.
   2. **Deterministic Entity & Number Invariant Check:** Before LLM QA even runs, a Python verifier checks that **all company names, job titles, start/end dates, degrees, institutions, GPA/metrics/numbers, and certifications** in the tailored output are subsets of `immutable_resume_facts` + `user_clarifications`. Any newly introduced skill token not in `immutable_resume_facts` or `user_clarifications` triggers an automatic `FAIL`.
   3. **Semantic Entailment Check (QA Auditor LLM):** Compares `(original_source_bullets, tailored_bullet)` and flags scope inflation (e.g., `"assisted with"` → `"led"`, `"built prototype"` → `"scaled to millions of users"`).

9. **How should the system preserve the original resume and maintain multiple tailored versions?**
   - **Immutable Master Record:** Store the uploaded resume PDF hash (SHA-256), original file path/blob, raw text, and parsed `ResumeIntelligenceReport` in a new `resumes` table that is **never mutated** after creation.
   - **Versioned Tailoring Table (`tailored_resumes`):** Store `(id, resume_id FK, job_id FK, version_number, strategy_json, tailored_content_json, latex_source, pdf_path, qa_report_json, compatibility_before, compatibility_after, status, parent_version_id, created_at)`. This enables side-by-side diffing, rollback, and applying one master resume to N different JDs.

---

## 10. Additional Agentic AI Project Ideas

Based on the actual modules already built (`pipeline_graph`, `SkillNormalizationService`, `CompatibilityEngine`, `ReviewService`, `MistralClient`), here are high-value agentic extensions evaluated without generic chatbot filler:

| Rank | Proposed Agent | Objective & Problem Solved | Inputs & Outputs | Tools & Interaction with Existing Code | New Components & LLM Need | Genuinely Agentic? | Complexity & Course Demo Value |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Autonomous Resume Tailoring & LaTeX Compilation Agent System** *(Central Proposal)* | Tailors a candidate's verified resume to a target JD, renders LaTeX, compiles PDF, and verifies zero fabrication | **In:** Resume PDF + JD URL/PDF<br>**Out:** Diff, `.tex`, verified `.pdf`, QA audit | Reuses JD `workflow_graph`, `ResumeService`, `SkillNormalizationService`, `CompatibilityEngine`, `MistralClient`, `PyMuPDF` | `app/tailoring/` LangGraph, Jinja2 LaTeX templates, `tectonic`/`pdflatex`, `resumes` & `tailored_resumes` DB tables. **LLM: Yes.** | **Yes** (Planning, tool use, compile-fix reflection, semantic QA loop, HITL) | **Medium–High** / **10/10 Demo** |
| **2** | **Verification-Grounded Cover Letter & Application Packet Agent** | Generates a factual, company-contextualized cover letter + tailored resume bundle, cross-checking every claim against the resume & JD | **In:** `ResumeIntelligenceReport`, `JobIntelligenceReport`, `TailoredResumePayload`<br>**Out:** LaTeX/PDF Cover Letter + claim-citation map | Reuses `FetchJDTool` (`about_company` section!), `CompatibilityEngine` strengths, `MistralClient` | Cover-letter LaTeX template + grounding verifier node sharing the tailoring LangGraph. **LLM: Yes.** | **Yes** (when paired with critique/grounding loop & shared state with tailoring) | **Low–Medium** / **8.5/10 Demo** |
| **3** | **Gap-Driven Learning Roadmap & Micro-Project Planner Agent** | Converts `critical_gaps` and `moderate_gaps` into a prioritized, dependency-ordered upskilling plan with realistic portfolio projects bridging existing skills to missing ones | **In:** `CompatibilityReport`, `ResumeIntelligenceReport`, `JobIntelligenceReport`<br>**Out:** Time-boxed study & project roadmap with milestone checks | Reuses `CompatibilityEngine` gap analysis & `TaxonomyRepository` skill descriptions | Prerequisite/dependency planner + optional web/docs search tool + persistence table. **LLM: Yes.** | **Yes** (multi-step dependency planning, estimating effort relative to current baseline, adapting to user time budget via HITL) | **Medium** / **8/10 Demo** |
| **4** | **Technical Interview Simulation & Gap-Probing Agent** | Conducts adaptive, role-specific technical interviews targeting the candidate's **exact missing/weak areas and claimed resume projects**, grading answers via rubric | **In:** `CompatibilityReport` + `ResumeIntelligenceReport` + `JobIntelligenceReport`<br>**Out:** Adaptive question sequence, rubric scores, feedback report | Reuses `CompatibilityEngine` (`matched`, `missing`, `critical_gaps`) and `ResumeIntelligenceReport.projects` | Stateful LangGraph interview state machine with difficulty escalation + rubric evaluator. **LLM: Yes.** | **Yes** (dynamic state transitions, adaptive probing based on user answers, rubric self-evaluation) | **Medium** / **8/10 Demo** |
| **5** | **Self-Healing Taxonomy Curation & Review Resolution Agent** | Automates the disconnected `ReviewQueue` by researching `OUT_OF_TAXONOMY` / low-confidence skills, proposing ESCO or `custom_taxonomy` entries, and requesting human sign-off | **In:** `ReviewQueue` rows + JD context<br>**Out:** Proposed taxonomy JSON patches + confidence justification | Reuses `ReviewService`, `ReviewQueue`, `AuditTrailSystem`, `CustomTaxonomyLoader`, `SkillNormalizationService` | Web-lookup/context tool, taxonomy patch generator, HITL approval UI calling `/reviews/{id}/*`. **LLM: Yes.** | **Yes** (resolves ambiguity across multiple sources, proposes schema-valid taxonomy updates, HITL) | **Low–Medium** / **7.5/10 Demo** |
| **6** | **Multi-Job Application Prioritization & Batch Triage Agent** | Evaluates 1 master resume against N ingested JDs, ranks applications by ROI (compatibility + gap closability + seniority fit), and triggers tailoring only for top-ranked matches | **In:** 1 Resume + N JD URLs/IDs<br>**Out:** Ranked application queue + per-job strategy recommendation | Reuses `JobRepository`, `PipelineService`, `CompatibilityEngine` | Batch ingestion + multi-criteria utility ranker + conditional sub-graph invocation for top K. **LLM: Optional/Hybrid.** | **Partially** (mostly batch scoring + routing; becomes agentic if deciding when to tailor vs skip) | **Low–Medium** / **7/10 Demo** |
| **7** | **Autonomous Job Discovery & Ingestion Agent** | Crawls career boards based on candidate profile, deduplicates postings, runs JD pipeline, and alerts on high-fit openings | **In:** Candidate profile + target criteria<br>**Out:** Ranked new JDs in DB | Reuses `SourceDetector`, `PlaywrightFetcher`, `RequestsFetcher`, `workflow_graph` | Scheduled crawler + search APIs + deduplication. **LLM: Light.** | **Yes** (query formulation, pagination decisions, filtering) — *high anti-bot/fragility risk* | **High** / **6.5/10 Demo** |
| **8** | **Career Path Planning Agent** | Recommends 1–3 year role transitions using skill adjacency graphs | **In:** `ResumeIntelligenceReport` + target career goals<br>**Out:** Stepwise role transitions | Reuses `TaxonomyRepository` embeddings | Needs full ESCO occupation-to-skill graph (not in current 36-skill JSON). **LLM: Yes.** | **Yes** (long-horizon planning) — *blocked by missing ESCO occupation dataset* | **High** / **6/10 Demo** |

*(Ideas like generic Application Tracking or Resume Version Comparison are better implemented as **deterministic UI/CRUD + diff utilities** rather than LLM agents.)*

---

## 11. Recommended Project Direction & Implementation Roadmap

### 11.1 Strongest Central Concept & Architecture

**Recommended Central Concept:** **Fact-Grounded Autonomous Resume Tailoring & LaTeX Compilation Studio** (extending Idea #1, optionally paired with Idea #2's Cover Letter generator as a Phase 4 bonus).

It directly builds on every implemented capability in the repository (JD LangGraph, ESCO normalization, Resume extraction, Compatibility scoring, Mistral JSON client), replaces the weakest part of the current UX (static advice that the user must still manually copy-paste into a resume), and naturally demonstrates **every core Agentic AI design pattern** without inventing contrived agents.

### 11.2 Recommended Hybrid Architecture: Deterministic Tools + 3 Specialized Agents

```mermaid
flowchart TD
    Start([User Uploads Master Resume + Target JD]) --> Prep["Deterministic Analysis Node\n(Reuse JD workflow_graph + ResumeService + CompatibilityEngine)"]
    Prep --> Strategist["Agent 1: Tailoring Strategist\n(Selects emphasis, keywords, rewrites plan)"]
    Strategist --> HITL1{"HITL Interrupt 1\nUser Approves Strategy & Clarifies Gaps"}
    HITL1 -- "Rejected / Edited" --> Strategist
    HITL1 -- "Approved + Clarifications" --> Writer["Agent 2: Tailoring Writer\n(Generates structured JSON w/ source_fact_ids)"]
    Writer --> Render["Deterministic Tool:\nLaTeX Escaper + Jinja2 Template + tectonic Compile"]
    Render -- "Compile Error\n(revisions < 3)" --> Writer
    Render -- "PDF Ready" --> DetQA["Deterministic Guardrail Check\n(Fact-ID provenance, entity/date invariants, page count)"]
    DetQA -- "Invariant Violation" --> Writer
    DetQA -- "Invariants OK" --> Critic["Agent 3: QA Semantic Auditor\n(Checks claim inflation & JD alignment)"]
    Critic -- "FAIL + Critique\n(revisions < 3)" --> Writer
    Critic -- "PASS" --> HITL2{"HITL Interrupt 2\nUser Reviews Diff + PDF Preview"}
    HITL2 -- "Request Tweaks" --> Writer
    HITL2 -- "Confirm & Persist" --> Save["Persist Tailored Version & Artifacts\n(PostgreSQL + Versioned .tex/.pdf)"]
    Save --> End([Downloadable Tailored PDF])
```

### 11.3 Reuse vs. Build Split

- **Reuse As-Is / Minor Fixes:** `app/ingestion/*`, `app/preprocessing/*`, `app/orchestration/graph/pipeline_graph.py` (JD extraction), `app/normalization/*` (expand `esco_skills.json`), `app/resume/*` (add `fact_id` tagging), `app/orchestration/mistral/mistral_client.py` (add DB audit logging), `app/database/*`, `app/logging/*`.
- **Keep Strictly Deterministic:** Web/PDF ingestion, text cleaning/segmentation, ESCO matching, compatibility scoring (fix substring matching!), LaTeX character escaping & Jinja2 rendering, `tectonic`/`pdflatex` compilation, entity/date/company/title invariant checks, PDF page-count inspection (`PyMuPDF`).
- **Build New:**
  1. PostgreSQL tables + Alembic migrations: `resumes`, `tailored_resumes`, `llm_invocations` (plus LangGraph `PostgresSaver` checkpoint tables).
  2. `app/tailoring/` module: `TailoringState`, Strategist/Writer/QA-Critic agents, Jinja2 LaTeX templates (e.g., clean ATS-friendly single-column template), `LaTeXCompilerTool`, `FactInvariantVerifier`.
  3. Streaming progress endpoint (SSE via `sse-starlette==3.4.4`, already installed in `requirements.txt`!) to replace `simulatePipelineStages()` in the frontend.
  4. Frontend UI extensions: Strategy Approval & Gap-Clarification modal, Side-by-Side Bullet Diff viewer with fact-provenance badges, `.tex` source viewer, embedded PDF preview + download, and Version History switcher.

### 11.4 Mapping to Agentic AI Course Concepts

| Agentic AI Concept | Concrete Implementation in This Project |
| :--- | :--- |
| **Goal-Directed Behaviour** | Maximize verified JD-to-resume alignment (`compatibility_before` → `compatibility_after`) within strict 1-page formatting and zero-fabrication constraints. |
| **Planning & Decision-Making** | Strategist Agent prioritizes which projects/experiences to promote, compress, or drop based on `CompatibilityReport` weights and page budget. |
| **Tool Use** | Agents invoke typed tools: `run_jd_pipeline`, `parse_resume`, `compute_compatibility`, `lookup_taxonomy`, `render_latex_template`, `compile_latex_pdf`, `inspect_pdf_layout`. |
| **Multi-Agent Collaboration** | Separation of concerns across **Strategist** (planner), **Writer** (generator), and **QA Auditor** (adversarial critic) prevents single-prompt self-bias. |
| **Shared State** | LangGraph `TailoringState` shares immutable source facts, strategy, compiled LaTeX diagnostics, QA critiques, and revision counters across all nodes. |
| **Conditional Routing** | Dynamic edges route based on compilation success, deterministic invariant checks, QA pass/fail verdict, retry budget, and HITL approval decisions. |
| **Reflection & Self-Correction** | Two concrete feedback loops: (1) LaTeX compiler errors fed back to Writer to fix syntax/overflow; (2) QA Auditor critique fed back to Writer to remove inflated claims. |
| **Human-in-the-Loop (HITL)** | Two LangGraph `interrupt()` checkpoints: pre-generation strategy/gap clarification and post-QA diff/PDF approval. |
| **Memory / Persistent Context** | Short-term graph checkpointing via `PostgresSaver` across HITL pauses; long-term persistence of immutable `resumes` + versioned `tailored_resumes` in PostgreSQL. |
| **Guardrails & Validation** | Zero-fabrication guardrails (`source_fact_ids` provenance, entity/date/skill subset verification), LaTeX command allowlisting (`-no-shell-escape`), Pydantic schema validation. |
| **Error Recovery** | `MistralClient` exponential backoff retries, deterministic schema-repair prompts, bounded `max_revisions` circuit-breaker, graceful escalation to user. |

### 11.5 Phased Implementation Roadmap

1. **Phase A — Foundation & Hardening (1–2 weeks):**
   - Fix `CompatibilityEngine` substring matching bug (use `esco_id` + word boundaries) and expand `esco_skills.json` / `custom_taxonomy`.
   - Fix or gate the un-fine-tuned `DebertaLoader` head; fix `black` formatting on `playwright_fetcher.py`.
   - Add `resumes` and `tailored_resumes` tables (Alembic migration) and assign `fact_id`s to parsed resume entries.
   - Add `tectonic` (or TeX Live) + `Jinja2` LaTeX template rendering and `PyMuPDF` page-count verification.
2. **Phase B — Core End-to-End Tailoring LangGraph (2 weeks):**
   - Implement `TailoringState`, Strategist Agent, Writer Agent, Deterministic `FactInvariantVerifier`, `LaTeXCompilerTool`, and QA Critic Agent inside a compiled LangGraph with reflection loops (`max_revisions = 3`).
   - Expose `POST /api/v1/tailor/start`, `GET /api/v1/tailor/{run_id}/stream` (SSE), and `GET /api/v1/tailor/{version_id}/pdf` + `/tex`.
3. **Phase C — Human-in-the-Loop Checkpointing & Frontend Studio (1–2 weeks):**
   - Wire LangGraph `PostgresSaver` checkpointing and `POST /api/v1/tailor/{run_id}/resume` for HITL `interrupt()` resumption.
   - Build Frontend Tailoring Studio: real SSE stage telemetry (replacing simulated timers), Strategy Approval & Gap Clarification form, Side-by-Side Bullet Diff, PDF preview, and Version History.
4. **Phase D — Polish, Evaluation & Optional Bonus Agent (1 week):**
   - Add real PostgreSQL integration tests in `tests/integration/`.
   - Build an automated evaluation harness measuring: (a) compatibility score delta, (b) 0% hallucinated entity rate, (c) LaTeX first-pass & post-reflection compile rate.
   - *(Optional Bonus)* Add a grounded Cover Letter generator node or wire the existing `ReviewQueue` into a Frontend Review Tab.

### 11.6 Suggested Final Course Demonstration Script

1. **Live Input:** Upload a real candidate resume PDF (stored immutably as `Master v0`) and paste a target Job Description URL.
2. **Deterministic Baseline:** Show the live SSE execution of the JD LangGraph + Resume parsing + Compatibility score (e.g., `62%` match, missing `FastAPI` and `Kubernetes` highlighted, `Python` & `Docker` matched).
3. **Agentic Planning & HITL #1:** Show the Strategist Agent's tailoring plan and gap-clarification prompt (e.g., *"You listed REST APIs in Python—did you use FastAPI? If not, we will NOT claim it."*). User declines `Kubernetes`/`FastAPI` and approves emphasizing backend API projects.
4. **Autonomous Generation + Self-Correction:** Demonstrate an intentional or live LaTeX/QA reflection loop (e.g., QA Auditor catches a slightly inflated verb or overfull 2nd page and routes back to the Writer Agent, which tightens bullets to fit cleanly on 1 page).
5. **HITL #2 & Artifact Export:** Show the side-by-side bullet diff with `source_fact_ids` provenance, before/after ATS keyword coverage, rendered PDF preview, and downloadable `.tex` + `.pdf` (`v1`), proving 100% factual fidelity to the original resume.

---

## 12. Glossary of Technical Terms

- **Alembic:** Schema migration tool for SQLAlchemy (`alembic/versions/`), tracking incremental PostgreSQL DDL changes.
- **ATS (Applicant Tracking System):** Software used by employers (e.g., Greenhouse, Lever, Workable) to parse, filter, and rank candidate resumes against job keywords.
- **Boilerplate Quarantine:** Identifying non-core legal/EEO/marketing text (`BoilerplateDetector`) and separating it into audit objects (`BoilerplateBlock`) rather than leaving it in job requirements.
- **Compatibility Engine:** Deterministic weighted scoring module (`app/compatibility/scoring/scoring.py`) comparing a `ResumeIntelligenceReport` against a `JobIntelligenceReport`.
- **DeBERTa-v3:** Transformer architecture (`microsoft/deberta-v3-small`) loaded in `DebertaLoader` via HuggingFace `transformers` for token classification.
- **ESCO Taxonomy:** European Skills, Competences, Qualifications and Occupations standard; represented locally in `app/normalization/taxonomy/esco_skills.json` (36 skills) plus `data/custom_taxonomy/`.
- **Gazetteer:** A curated lexicon/list of known entity strings (`_GAZETTEER_SKILLS`) matched via regular expressions for high-precision extraction.
- **Human-in-the-Loop (HITL):** Workflow pattern pausing or queuing automated decisions for human verification (`ReviewQueue` in PostgreSQL; `interrupt()` in LangGraph extensions).
- **LangGraph:** Stateful graph orchestration framework (`langgraph`) used to define nodes, edges, reducers (`PipelineState`), and conditional routing (`pipeline_graph.py`).
- **MCP (Model Context Protocol):** Open protocol for exposing tools to LLM agents; implemented here as internal Python wrappers (`BaseMCPTool`, `MCPToolRegistry`) without an external protocol server.
- **Mistral Small (`mistral-small-latest`):** Commercial LLM accessed via `mistralai` SDK (`MistralClient`) in JSON object mode.
- **Playwright:** Browser automation library (`PlaywrightFetcher`) used to render JavaScript-heavy ATS pages (Greenhouse, Lever, Workable) in headless Chromium.
- **RapidFuzz:** Fast C++ string-similarity library used for fuzzy heading matching (`HeadingDetector`) and fuzzy skill matching (`FuzzyMatcher`).
- **SentenceTransformer (`all-MiniLM-L6-v2`):** Embedding model generating 384-dimensional dense vectors for cosine-similarity skill matching (`EmbeddingMatcher`).
- **Trafilatura:** Python web scraping library (`TrafilaturaParser`) that strips HTML navigation/ads and extracts main article/JD text and metadata.
- **Zustand:** Lightweight React state management library (`frontend/src/store/useStore.ts`) holding reports, active dashboard tab, and UI progress state.
