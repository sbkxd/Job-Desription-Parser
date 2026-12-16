# Landr – Demo Video Script

**Total Duration:** ~4 minutes

1. **0:00–0:30 | Introduction**: Introduce Landr, the problem of disconnected job-search tools and LLM resume hallucinations, and the 3-member equal contribution.
2. **0:30–1:00 | Unified Pipeline Upload**: Open `http://localhost:3000`, enter JWT token, upload a synthetic Master Resume PDF and target Job Description, and click **Start Continuous Workflow**.
3. **1:00–1:30 | Compatibility & Application Context**: Show extracted compatibility score and Stage 4 prompt asking *"Have you already applied?"*. Select `NOT_APPLIED` or `APPLIED`.
4. **1:30–2:15 | Strategy Approval (HITL A)**: Review Agent A's tailoring strategy and click **Approve Strategy & Generate Resume**.
5. **2:15–3:00 | Evidence-Backed Resume & QA (HITL B)**: Show the tailored resume, `source_fact_ids` provenance, and QA Auditor `PASS` report. Click **Approve Final Resume & Compile PDF**.
6. **3:00–3:30 | Validated PDF Download**: Download the compiled PDF/TeX artifact and open it.
7. **3:30–4:00 | Agent Activity & Persistence**: Scroll to **Agent Activity** to show persisted `AgentExecution` records in Neon PostgreSQL.
