# Walkthrough - JD Skill Extraction Pipeline

## What Was Built

### Phase 1: Environment Setup & Infrastructure
- Initial repository scaffolding (Phase 0).
- Development tooling configuration (Milestone 1.1) including pre-commit, Black, Ruff, and MyPy.
- Centralized application settings (Milestone 1.2) using Pydantic Settings supporting environment overrides, and automatically calculating PostgreSQL async/sync URLs.
- Structured logging infrastructure (Milestone 1.3) using `structlog` for structured JSON output and request correlation tracking middleware.
- Database foundation layer (Milestone 1.4) configuring asynchronous SQLAlchemy engine and connection pooling.
- Alembic migration environment initialized (Milestone 1.5) — initial revision `3bc883988942` wired to project `Base` metadata.
- Core domain models (Milestone 1.6): `Job`, `Skill`, `JobSkill`, `ReviewQueue`, `ProcessingRun`, `AuditLog` with SQLAlchemy 2.0 `Mapped` annotations and cascade relationships. Alembic migration `a1b2c3d4e5f6` adds full schema.
- Repository pattern (Milestone 1.7): `AbstractRepository`, `SQLAlchemyRepository` base, `JobRepository`, `SkillRepository`.
- FastAPI application factory (Milestone 1.8): async lifespan management, CORS, structured logging middleware, `/api/v1/health/live` + `/api/v1/health/ready` endpoints.
- Testing foundation (Milestone 1.9): 41 unit tests, 94% coverage.
- CI/CD (Milestone 1.10): GitHub Actions workflow — lint, unit test, integration test jobs with PostgreSQL service container.

### Phase 2: Ingestion Framework
- **Ingestion Domain Schemas** (`app/ingestion/schemas/schemas.py`):
  - `SourceType` enum: `naukri`, `foundit`, `indeed`, `greenhouse`, `lever`, `workable`, `generic_ats`, `pdf`, `unknown`.
  - `FetchStatus` enum: `success`, `failed`, `partial`, `timeout`, `blocked`.
  - `DocumentMetadata`: captures OG tags, HTTP status, content type, word count, structured data.
  - `FetchedDocument`: normalized output schema with `to_output()` contract for downstream stages.
  - `IngestionRequest`: validated URL input (http/https only, 5–120s timeout bounds).
  - `IngestionResponse`: wraps success/failure with optional `FetchedDocument` and timing.

- **Source Detection Engine** (`app/ingestion/detectors/url_detector.py`):
  - `SourceDetector.detect(url)` — maps URL → `SourceType` using domain/path rules.
  - `requires_javascript(source_type)` — True for Greenhouse, Lever, Workable.
  - `is_supported(source_type)` — False for `UNKNOWN`.
  - Module-level `detector` singleton for convenience.

- **Requests Fetcher** (`app/ingestion/fetchers/requests_fetcher.py`):
  - `RequestsFetcher` — synchronous fetcher using `requests.Session`.
  - 3-UA rotation pool, configurable retry/backoff, `extra_headers` support.
  - Returns `FetchResult` dataclass: `url`, `html`, `status_code`, `content_type`, `duration_ms`, `final_url`, `success`, `error`, `response_headers`.
  - Context manager support (`with RequestsFetcher() as f:`).

- **Trafilatura Content Extractor** (`app/ingestion/parsers/trafilatura_parser.py`):
  - `TrafilaturaParser` — 3-tier extraction: primary Trafilatura → broad-recall Trafilatura → BS4 plaintext fallback.
  - Config-tuned for short JDs (`MIN_EXTRACTED_SIZE=200`, `MIN_DUPLCHECK_SIZE=100`).
  - Returns `ParseResult`: `raw_text`, `title`, `description`, `author`, `date`, `url`, `language`, `word_count`, `success`, `error`, `metadata`.
  - Never raises — all errors captured in `ParseResult.error`.

- **Playwright Fetcher** (`app/ingestion/fetchers/playwright_fetcher.py`):
  - `PlaywrightFetcher` — async headless Chromium fetcher.
  - Configurable timeout, wait strategy (`networkidle`/`load`/`domcontentloaded`), scroll-to-trigger lazy content.
  - Bot-evasion headers, console error capture.
  - Returns `PlaywrightResult` dataclass.
  - Graceful degradation when Playwright is not installed.
  - Never raises — all errors captured in `PlaywrightResult.error`.

### Phase 3: Preprocessing & JD Segmentation
- **Preprocessing Schemas** (`app/preprocessing/schemas/schemas.py`):
  - `SectionType` enum: `responsibilities`, `requirements`, `nice_to_have`, `about_company`, `benefits`, `other`.
  - `BoilerplateCategory` enum: `equal_opportunity`, `legal_disclaimer`, `privacy_statement`, `application_instructions`, `recruitment_marketing`, `generic_policy`.
  - `RawDocument`, `BoilerplateBlock`, `Section`, `SegmentedDocument`, `SegmentationResult` schemas.
- **Text Cleaning Pipeline** (`app/preprocessing/cleaners/text_cleaner.py`):
  - 9-step deterministic transformations normalizing whitespace, line-endings, and HTML entities.
  - Standardizes various unicode bullet characters to hyphenated prefix (`- `) while preserving indents.
- **Boilerplate Detection** (`app/preprocessing/classifiers/boilerplate_detector.py`):
  - Scans 50+ patterns across 6 categories. Removes boilerplate lines and preserves them for auditing.
- **Heading Detector & Normalizer** (`app/preprocessing/normalizers/heading_normalizer.py` & `app/preprocessing/segmenters/heading_detector.py`):
  - Classifies headings using an alias dictionary, RapidFuzz fuzzy matches, and structural heuristics.
- **Section Segmenter & Classifier** (`app/preprocessing/classifiers/section_classifier.py` & `app/preprocessing/segmenters/section_segmenter.py`):
  - Segments lines at heading boundaries. Classifies sections based on heading type and bag-of-words keyword rules.
- **Segmentation Service** (`app/preprocessing/services/segmentation_service.py`):
  - Orchestrates cleaning, boilerplate detection, and classification. Logs timing and outputs results.
- **Few-Shot Prompt Skill File** (`skills/segment_jd.md`):
  - Few-shot examples and parsing rules for LLMs.

### Phase 3.5: JD Noise Filtering, Section Purification & Content Quality Hardening
- **Noise Taxonomy & Rule Engine** (`app/preprocessing/noise/rules/`):
  - Abstract base `NoiseRule` evaluated on line level.
  - Concrete rule implementations for Contact Information, ATS Form Artifacts, LinkedIn Board Artifacts, Job Board Recommendations, Employment Metadata, Company Legal Text, and Navigation Help text.
- **Configurable Patterns Library** (`app/preprocessing/noise/patterns/patterns.py`):
  - Centralized configurable regex patterns for email, phone, URL, metadata labels, and board recommends.
- **Platform-Specific Cleaners** (`app/preprocessing/noise/services/noise_filter.py`):
  - Handles site-specific sanitization templates for LinkedIn, Naukri, Foundit, Greenhouse, Lever, and Workable.
- **Content Type Classifier** (`app/preprocessing/noise/classifiers/content_classifier.py`):
  - Non-LLM classifier mapping lines to RESPONSIBILITY, QUALIFICATION, SKILL, EDUCATION, BENEFIT, COMPANY_INFO, CONTACT_INFO, METADATA, or NOISE.
- **Section Purifier & Quality Metrics** (`app/preprocessing/noise/validators/section_purifier.py`):
  - Filters out mismatched lines from specific sections post-segmentation (e.g. rejecting metadata/contact info in Responsibilities) and computes quality scores.
- **Integration**:
  - Embedded into `SegmentationService` to run noise filtering pre-segmentation, and section purification post-segmentation. Quality scores and metrics are saved in SegmentedDocument metadata.

### Phase 4: Information Extraction Engine
- **Extraction Domain Schemas** (`app/extraction/schemas/schemas.py`):
  - `SkillMention`, `ExperienceRequirement`, `SeniorityLevel`, `RequirementClassification`, and `ExtractionResult` using Pydantic v2.
- **Model Management & DeBERTa Loader** (`app/extraction/models/`):
  - `ModelManager` and `DebertaLoader` providing lazy-loading, singleton instantiation, CPU/GPU detection, caching, and clean lifecycle management.
- **Skills Extraction Engine** (`app/extraction/skills/skills_extractor.py`):
  - Dual-path skill extractor blending a regex Gazetteer (high precision) and DeBERTa-v3 NER model (high recall) for flexible detection. Includes post-processing logic (deduplication, casing resolution, and punctuation cleaning).
- **Experience Extraction Engine** (`app/extraction/experience/experience_extractor.py`):
  - Regular expression parser extracting experience bounds (`min_years` and `max_years`) handling plus notations, exact numbers, and ranges.
- **Seniority Extraction Engine** (`app/extraction/seniority/seniority_extractor.py`):
  - Classifier using title keyword checks, body text matching, and experience years fallback mapping.
- **Requirement Classifier** (`app/extraction/requirements/requirement_classifier.py`):
  - Deterministic rules identifying whether a sentence dictates a `Required`, `Preferred`, or `Optional` qualification.
- **Extraction Orchestrator** (`app/extraction/services/extraction_service.py`):
  - Orchestrator (`ExtractionService`) compiling outputs into a unified `ExtractionResult`.
- **Extraction Endpoint** (`POST /api/v1/extract`):
  - REST endpoint to trigger the information extraction pipeline.
- **Few-Shot Prompt Skill Files** (`skills/extract_skills.md` & `skills/classify_requirement.md`):
  - System prompts and rules for model evaluation.

### Phase 5: ESCO Normalization & Taxonomy Integration
- **Normalization Schemas** (`app/normalization/schemas/schemas.py`):
  - Pydantic v2 schemas: `RawSkill`, `EscoSkill`, `SkillCandidate`, `NormalizedSkill`, `MatchResult`, `NormalizationResult`.
- **Taxonomy Loaders & Repositories** (`app/normalization/loaders/taxonomy_loader.py` & `app/normalization/taxonomy/taxonomy_repository.py`):
  - Local dataset loader parsing ESCO skills from JSON.
  - In-memory singleton caching exact index, alias index, and sentence embeddings on startup.
- **Multi-layered Matchers** (`app/normalization/matchers/`):
  - `ExactMatcher`: Case-insensitive exact name lookup (confidence = 1.0).
  - `AliasMatcher`: Match against known abbreviations/shorthands (confidence = 0.95).
  - `FuzzyMatcher`: RapidFuzz string distance matching with Top-k candidate retrieval.
  - `EmbeddingMatcher`: sentence-transformers (`all-MiniLM-L6-v2`) cosine similarity semantic match.
- **Candidate Ranker & Confidence Engine** (`app/normalization/rankers/candidate_ranker.py`):
  - Resolves duplicate matches, ranks candidates, and calculates deterministic confidence scores.
- **Skill Normalization Service** (`app/normalization/services/normalization_service.py`):
  - Orchestrator driving preprocessing, exact, alias, fuzzy, and embedding match cascades.
- **Normalization Endpoint** (`POST /api/v1/normalize/skills`):
  - REST API endpoint for standardizing raw skill arrays.
- **Skill File & Dataset**:
  - `skills/normalize_skill.md` detailing system prompts, constraints, and edge case rules.
  - `tests/fixtures/normalization/skills_fixtures.json` providing reference software, data science, database, and devops skill fixtures.

### Phase 6: Review System, Taxonomy Gaps & Quality Control
- **Review Schemas** (`app/review/schemas/schemas.py`):
  - Pydantic v2 schemas: `ReviewItem`, `ReviewDecision`, `AuditRecord`, `ReviewResult`, `ReviewStatusSchema`.
- **Confidence Evaluator & Out-of-Taxonomy Detector** (`app/review/evaluators/`):
  - `ConfidenceEvaluator`: Maps matching confidence scores against configurable thresholds.
  - `OutOfTaxonomyDetector`: Identifies modern skills (e.g. LangChain, CrewAI) absent from ESCO.
- **Custom Taxonomy Extension Framework** (`app/normalization/loaders/custom_taxonomy_loader.py`):
  - Loads optional, version-controlled custom taxonomy files from `data/custom_taxonomy/`.
- **Review Queue System & Decision Engine** (`app/review/queues/` & `app/review/decisions/`):
  - `ReviewQueueManager`: Manages persistent queue status transitions.
  - `ReviewDecisionService`: Applies reviewer actions (approve, reject, correct/replace).
- **Audit Trail System** (`app/review/audit/audit_trail.py`):
  - Persists structured logs of all reviewer actions, confidence scores, and timestamps in database.
- **Review Orchestration Service** (`app/review/services/review_service.py`):
  - Coordinates flagging, queue insertions, human decisions, and auditing.
- **Review APIs** (`app/api/v1/endpoints/review.py`):
  - Routes: `GET /reviews`, `GET /reviews/{id}`, `POST /reviews/{id}/approve`, `POST /reviews/{id}/reject`, `POST /reviews/{id}/correct`.
- **Review Skill File & Fixtures**:
  - `skills/review_flag.md` defining QC rules, edge cases, and JSON schemas.
  - `tests/fixtures/review/review_fixtures.json` dataset for testing low confidence, out-of-taxonomy, and alias conflict cases.

### Phase 7: LangGraph Orchestration, MCP Tools & Mistral Integration
- **Pipeline State Design** (`app/orchestration/state/state.py`):
  - `PipelineState` TypedDict tracking input, output, errors, and timing metadata across stages.
  - Implements custom list/dict merge reducers to aggregate logs and execution step metrics.
- **LangGraph central orchestration** (`app/orchestration/graph/pipeline_graph.py`):
  - Builds and compiles `workflow_graph` consisting of nodes for fetching, segmenting, extracting, normalizing, evaluating, fallback-resolving, queueing, and persisting.
  - Exposes visual graph generator rendering to `docs/graphs/pipeline_flow.md`.
- **Conditional Routing** (`app/orchestration/routing/router.py` & `app/orchestration/nodes/review_eval_node.py`):
  - Evaluates extracted confidence levels. Mappings with confidence scores >= 0.90 skip LLM logic. Ambiguous or out-of-taxonomy items route to Mistral fallback resolution.
- **Mistral Client & Prompt Builder** (`app/orchestration/mistral/`):
  - Official Async SDK client communicating with Mistral API (`mistral-small-latest`) using dynamic retries, structured JSON formatting, validation, latency, and token usage metrics.
- **Model Context Protocol (MCP) Bindings** (`app/orchestration/mcp/`):
  - Exposes domain capabilities (`fetch_jd`, `run_ner`, `lookup_taxonomy`, `save_parsed_jd`) through standardized tool contracts.
- **Unified Pipeline API Endpoint** (`POST /api/v1/pipeline/run`):
  - Exposes the E2E orchestrated graph pipeline to clients, executing all stages synchronously and returning the finalized state.
- **Execution Auditing** (`app/models/models.py` & `app/orchestration/services/pipeline_service.py`):
  - Persists diagnostic events (`pipeline_events`) and overall execution duration/status (`processing_runs`) to the database.

### Phase 9: Final Output Formatter Integration
- **Presentation Layer Schemas** (`app/presentation/schemas/job_intelligence.py`):
  - Defines `JobIntelligenceReport` as the public schema contract separating internal execution state from business-facing responses.
- **Job Intelligence Formatter** (`app/presentation/formatters/job_intelligence_formatter.py`):
  - Restructures, cleans, and deduplicates the internal `PipelineState` into the clean business intelligence schema.
  - Automatically identifies required vs preferred skills, extracts education requirements, removes boilerplate from responsibilities, and aggregates the technology stack.
- **Debug endpoint** (`GET /api/v1/pipeline/debug/{job_id}`):
  - Fetches the full unformatted `PipelineState` from the database for full observability and diagnostics.

### Phase 8A: Complete Frontend Implementation
- **Production Next.js 15 App** (`frontend/`):
  - Created a single-page workspace interface in TypeScript, React 19, and Tailwind CSS.
- **Theme & Styles**:
  - Implemented custom CSS variables for dark-first design, custom scrollbars, and neon glow/glassmorphism details (`src/app/globals.css`).
- **Telemetry Visualizer Component** (`src/components/PipelineVisualizer.tsx`):
  - Displays sequentially animated nodes for LangGraph stages (Ingestion → Segmentation → Extraction → Normalization → Review → Report).
- **Results Dashboard & Analytics Component** (`src/components/ResultsDashboard.tsx`):
  - Renders cards for Job Information, Role Profile, Skills, Stack Cloud, Timelines, Checklists, and Audit Summary.
  - Renders Recharts analytical graphs (Skill distribution bar chart, category breakdown radar, and execution confidence area chart).
  - Implemented file download actions (JSON and CSV) and copy results trigger.
- **Backend File Upload** (`app/api/v1/endpoints/pipeline.py`):
  - Added a new `POST /run/upload` endpoint allowing clients to upload raw PDF files directly from the browser drag-and-drop zone.

## Why It Exists
- The settings module ensures the application fails fast if configuration is missing.
- Structured JSON logging provides machine-readable records for cloud environments.
- The dual-fetcher strategy handles both static ATS pages (cheaper) and JS-rendered boards (richer, required for Greenhouse/Lever/Workable).
- Trafilatura's content heuristics strip navigation, ads, and boilerplate — ideal for job descriptions.
- `FetchedDocument.to_output()` provides a stable contract for future NLP pipeline stages.
- Dual-path skills extraction ensures exact-match technical words (e.g. C++) are caught via Gazetteer, while long-tail terms are discovered by the NER classifier.
- Rule-based experience, seniority, and requirement classifiers provide stable baseline logic before LLM integrations.
- LangGraph orchestration guarantees reliable state tracking, transparent execution logs, and seamless integration of deterministic rules with local LLM fallbacks.
- The Next.js frontend delivers a premium, highly responsive user interface for talent acquisition teams and candidates.
- The upload API endpoint allows browser drag-and-drop uploads for local PDF analysis.


## How It Works

### Ingestion Pipeline
1. `IngestionRequest` is validated (URL scheme, timeout bounds).
2. `SourceDetector.detect(url)` → `SourceType` determines fetcher choice.
3. If `requires_javascript(source_type)` → `PlaywrightFetcher.fetch(url)` (async).
4. Otherwise → `RequestsFetcher.fetch(url)` (sync).
5. Raw HTML is passed to `TrafilaturaParser.parse(html, url)` → `ParseResult`.
6. `FetchedDocument` is assembled from parse results and metadata.

### Preprocessing & Segmentation Pipeline
1. `RawDocument` text is normalized and cleaned via `TextCleaner`.
2. Cleaned text lines are evaluated for boilerplate via `BoilerplateDetector`. Matches are quarantined.
3. Remaining clean lines are segmented into raw sections on heading boundaries via `SectionSegmenter` using the `HeadingDetector` rules.
4. Each raw section is classified into a canonical `SectionType` and scored with a confidence score in `[0.0, 1.0]` by the `SectionClassifier`.
5. The `SegmentedDocument` is wrapped in a `SegmentationResult` and returned.

### Information Extraction Pipeline
1. `segmented_document` sections are fed into the orchestrator.
2. `SkillsExtractor` identifies raw skill mentions from responsibilities/requirements/nice-to_have sections, merges overlapping spans, resolves casings, and deduplicates them.
3. `ExperienceExtractor` parses years of experience bounds from requirements sections.
4. `SeniorityExtractor` evaluates title patterns and falls back to experience-years mapping.
5. `RequirementClassifier` maps requirement sentences to `Required`/`Preferred`/`Optional`.
6. Output is validated and compiled into an `ExtractionResult` Pydantic payload.

### Skill Normalization Pipeline
1. A list of raw skills is sent to `SkillNormalizationService`.
2. Each skill goes through standard preprocessing (lowercasing, suffix cleanup, spacing standardization).
3. `ExactMatcher` searches for exact matches in canonical taxonomy names.
4. If not resolved, `AliasMatcher` matches alternative labels.
5. If still not resolved, `FuzzyMatcher` searches for fuzzy variations using RapidFuzz.
6. If still not resolved, `EmbeddingMatcher` generates semantic vectors and performs a similarity check against cached taxonomy embeddings.
7. Matches are routed to `CandidateRanker` and `ConfidenceEngine` to filter candidates above thresholds, resolve duplicates, and assign explainable confidence scores.
8. Unresolved skills are marked as `unmapped` with a 0.0 confidence level.

### LangGraph Central Orchestration Flow
1. **Fetch Node**: Retrieves URL or local PDF content, loading the text into `raw_document` of the `PipelineState`.
2. **Segment Node**: Normalizes text and splits content into logical structured sections.
3. **Extract Node**: Conducts Gazetteer and NER keyword extractions for skills, experience bounds, and seniority levels.
4. **Normalize Node**: Standardization check matching skills to ESCO concepts.
5. **Review Evaluation Node**: Examines minimum match confidence score. If below 0.90 threshold or modern term not found in taxonomy, redirects routing to Mistral Resolution.
6. **Mistral Resolution Node (Fallback)**: Invokes `mistral-small-latest` dynamically to resolve taxonomy ambiguity or classify out-of-taxonomy items using official API.
7. **Review Queue Node**: Persists items flagged for human verification to review queues.
8. **Persistence Node**: Writes final structured outputs to the database and logs individual timing metrics in `pipeline_events`.

### Configure Logging
- `app/logging/logger.py`: `configure_logging(log_level?, json_logs?)` sets up structlog with environment-aware renderer.
- LOCAL environment → `ConsoleRenderer` (colored). Production → `JSONRenderer`.
- `json_logs` and `log_level` parameters allow `main.py` to override defaults from settings.

### Repository Pattern
- `SQLAlchemyRepository[T]` (generic base): `get`, `add`, `delete`, `list`.
- `JobRepository`: `list_by_status`, `list_pending_review`, `update_status`, `get_with_skills`.
- `SkillRepository`: `get_by_name`, `get_by_esco_code`, `search_by_category`, `get_or_create`.

## How to Run

### Start the Database
```bash
docker compose up db -d
```

### Run Alembic Migrations
```bash
.venv\Scripts\alembic upgrade head
```

### Start the API
```bash
.venv\Scripts\uvicorn app.main:app --reload
```

### Start the Frontend App
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000` to interact with the platform.

### API Endpoints Available
- `GET /api/v1/health/live` — Liveness probe
- `GET /api/v1/health/ready` — Readiness probe (checks DB)
- `POST /api/v1/preprocess/segment` — Preprocesses and segments raw JD text
- `POST /api/v1/extract` — Extracts structured skills, experience, seniority, and requirement types
- `POST /api/v1/normalize/skills` — Normalizes raw skills to canonical ESCO terms
- `GET /api/v1/reviews` — Lists active review queue items
- `GET /api/v1/reviews/{id}` — Gets details of a review queue item
- `POST /api/v1/reviews/{id}/approve` — Approves a suggested skill mapping
- `POST /api/v1/reviews/{id}/reject` — Rejects a suggested skill mapping
- `POST /api/v1/reviews/{id}/correct` — Overrides a suggested skill mapping
- `POST /api/v1/pipeline/run/url` — Runs the E2E orchestrated LangGraph pipeline on a URL (returns JobIntelligenceReport)
- `POST /api/v1/pipeline/run/pdf` — Runs the E2E orchestrated LangGraph pipeline on a local PDF file (returns JobIntelligenceReport)
- `POST /api/v1/pipeline/run/upload` — Accepts uploaded PDF files, saves them, and runs the LangGraph pipeline (returns JobIntelligenceReport)
- `GET /api/v1/pipeline/debug/{job_id}` — Retrieves the full unformatted PipelineState for the latest run of a given job_id
- `GET /docs` — Swagger UI
- `GET /redoc` — ReDoc UI

## How to Test

Run backend unit test suite:
```bash
.venv\Scripts\pytest tests/unit/ -v
```

Compile and type-check the Next.js frontend production bundle:
```bash
cd frontend
npm run build
```

Run quality checks:
```bash
.venv\Scripts\python -m ruff check app/
.venv\Scripts\python -m black --check app/
.venv\Scripts\python -m mypy app/
```

### Test Coverage Summary (Phase 7 Complete)
| Module | Coverage |
|--------|----------|
| `app/config/` | 100% |
| `app/database/` | 92% |
| `app/logging/` | 95% |
| `app/models/models.py` | 100% |
| `app/repositories/` | 83% |
| `app/ingestion/` | 82% (Playwright live paths mocked) |
| `app/preprocessing/` | 94% |
| `app/extraction/` | 91% |
| `app/normalization/` | 98% |
| app/review/ | 92% |
| app/orchestration/ | 82% (Sub-nodes mocked to avoid running live heavy models) |
| app/resume/ | 95% (Fully tested parser, extractor, and service) |
| **Total** | **86%** |

## Phase 8 Expansion: Resume Ingestion & Resume Intelligence

### What Was Built
- **Directory Scaffolding**: Structured the resume module (`app/resume/`) containing ingestion, extraction, normalization, schemas, services, and validators (Milestone 8.1).
- **Resume Ingestion**: Developed `ResumeParser` in `app/resume/ingestion/parser.py` using `pdfminer.high_level.extract_text` to parse local PDF files (Milestone 8.2).
- **Resume Segmentation**: Implemented `ResumeExtractor` in `app/resume/extraction/extractor.py` using `MistralClient` to extract Candidate Profile, Education, Experience, Projects, Skills, Certifications, Summary, Achievements, and Publications (Milestone 8.3).
- **Skill Normalization**: Integrated `SkillNormalizationService` in `ResumeService` to normalize extracted skills against the ESCO taxonomy, producing confidence scores (Milestone 8.4).
- **Canonical Schemas**: Designed Pydantic v2 schemas in `app/resume/schemas/schemas.py` representing `ResumeIntelligenceReport` (Milestone 8.5).
- **FastAPI Endpoints**: Registered routes `POST /resume/analyze` and `POST /api/v1/resume/analyze` in `app/api/v1/endpoints/resume_api.py`.

### How It Works
1. A candidate uploads their resume PDF to `POST /resume/analyze`.
2. `ResumeParser` extracts raw text from the PDF.
3. `ResumeExtractor` calls Mistral AI (`mistral-small-latest`) to segment raw text into a structured profile, projects, experience, and raw skill list.
4. `ResumeService` maps raw skills to the ESCO taxonomy using `SkillNormalizationService` and fills in normalized skill names and confidence scores.
5. Temporary uploaded PDF files are deleted, and the complete `ResumeIntelligenceReport` JSON payload is returned.

### How to Run
Analyze a resume PDF using Curl:
```bash
curl -X POST http://localhost:8000/resume/analyze -F "file=@tests/fixtures/resume/student_resume.json"
```

### How to Test
Run the new resume unit test suite:
```bash
.venv\Scripts\pytest tests/unit/test_resume.py -v
```

## Phase 9 Expansion: Job ↔ Resume Compatibility Engine

### What Was Built
- **Compatibility Scoring Engine**: Scaffolded `app/compatibility/` structure containing scoring engines and services (Milestone 9.1).
- **Skill Matching**: Compares resume skills (raw and normalized) against JD requirements, sorting into matched, missing, and additional skill sets (Milestone 9.2).
- **Experience Matching**: Computes candidate years vs JD minimum experience requirements and flags gap years (Milestone 9.3).
- **Education Matching**: Maps candidate degrees to required levels (Bachelor's, Master's, Ph.D.) and returns matching status (Milestone 9.4).
- **Weighted Scores**: Formulates explainable scoring: Skills (50%), Experience (25%), Education (10%), Projects (10%), Certs (5%) normalized to a scale of 0-100 (Milestone 9.5).
- **Gap & Strength Analyses**: Identifies critical/moderate/minor gaps and candidate strengths (Milestones 9.6, 9.7).
- **FastAPI Endpoints**: Registered endpoints `POST /compatibility/analyze`, `POST /compatibility/analyze-pdf`, and `POST /compatibility/analyze-url` in `app/api/v1/endpoints/compatibility_api.py`.

### How to Run
Compare a pre-parsed Resume and Job description directly:
```bash
curl -X POST http://localhost:8000/compatibility/analyze -H "Content-Type: application/json" -d '{"resume": {...}, "job": {...}}'
```

Compare an uploaded resume PDF against a database Job ID:
```bash
curl -X POST http://localhost:8000/compatibility/analyze-pdf -F "resume_file=@my_resume.pdf" -F "job_id=my-job-uuid-here"
```

### How to Test
Run the compatibility unit test suite:
```bash
.venv\Scripts\pytest tests/unit/test_compatibility.py -v
```

## Phase 10 Expansion: Mistral Resume Recommendations & Optimization Engine

### What Was Built
- **Personalized Recommendations**: Design and implement the Mistral prompt template framework (`app/recommendations/prompts/prompts.py`) to instruct `mistral-small-latest` to analyze matching reports without fact fabrication.
- **Section-Level Suggestions**: Generated advisory items categorizing improvements (e.g. Missing Skills, Keyword optimizations, Certifications, Projects).
- **ATS Keyword Gap Analysis**: Highlighted missing/low-coverage terms and instructions on integrating them naturally.
- **Application Readiness Score**: Aggregated compatibility scores and LLM recommendations into a readiness rating (0-100) and actionable summary.
- **FastAPI Endpoints**: Registered endpoints `POST /resume/recommendations` and `POST /api/v1/resume/recommendations` that orchestrate the full scoring and Mistral AI flow.

### How to Run
Trigger recommendations generation using Curl:
```bash
curl -X POST http://localhost:8000/resume/recommendations -H "Content-Type: application/json" -d '{"resume": {...}, "job": {...}}'
```

### How to Test
Run the recommendations unit test suite:
```bash
.venv\Scripts\pytest tests/unit/test_recommendations.py -v
```

---

## Landr Phase 2: Persistent Multi-Agent Orchestration Infrastructure

### What Was Built
- **Typed Shared State (`app/orchestration/state/landr_state.py`)**: `LandrState` (`TypedDict`) with LangGraph reducers (`append_list`, `merge_dict`), `LandrStateModel` Pydantic validator/serializer, and `redact_sensitive_data()`.
- **PostgreSQL Checkpointing (`app/orchestration/checkpoints/postgres_checkpointer.py`)**: `PostgresCheckpointerManager` using `AsyncPostgresSaver` (`langgraph-checkpoint-postgres`) + `AsyncConnectionPool`, wired into FastAPI lifespan in `app/main.py` (`MemorySaver` isolated to unit tests only).
- **Persistent Database Models & Migration**: `AgentExecution`, `AgentAuditEvent`, `HumanApproval`, `ToolExecution` in `app/models/models.py` + Alembic migration `c2d3e4f5a6b7`.
- **Central Tool Registry (`app/orchestration/tools/`)**: `CentralToolRegistry` enforcing duplicate rejection, Pydantic I/O validation, permission checks, timeouts, idempotency, and DB audit logging, demonstrated with `echo_diagnostic` and `sample_readiness_check`.
- **Human-in-the-Loop Approval & Execution Monitoring (`app/orchestration/approvals/`, `app/orchestration/monitoring/`)**: `ApprovalService` + `ExecutionMonitorService` with strict user ownership, thread-binding, and duplicate/stale checks.
- **Landr Orchestrator & Authenticated API (`app/orchestration/graph/landr_graph.py`, `landr_service.py`, `app/api/v1/endpoints/orchestration.py`)**: End-to-end demonstration workflow using `langgraph.types.interrupt()` and `Command(resume=...)` across approval and rejection paths.

### How to Run & Test
```powershell
# From D:\Altrosyn - JD Parser\JD Parser
.venv\Scripts\alembic upgrade head
.venv\Scripts\uvicorn app.main:app --reload --port 8000
.venv\Scripts\pytest tests/unit/test_landr_infrastructure.py -v
```
