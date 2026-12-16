'use client';

import React, { useState } from 'react';

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

interface ArtifactItem {
  id: string;
  artifact_type: string;
  file_size: number;
  validation_status: string;
}

interface WorkflowState {
  thread_id: string;
  execution_id: string;
  current_stage: string;
  status: string;
  awaiting_action?: string | null;
  master_resume_id: string;
  resume_char_count: number;
  facts_count: number;
  job_title: string;
  company_name: string;
  compatibility_score: number;
  matched_skills: string[];
  missing_skills: string[];
  application_id?: string | null;
  application_status?: string | null;
  tailoring_session_id?: string | null;
  strategy?: Record<string, unknown> | null;
  tailored_resume?: Record<string, unknown> | null;
  qa_report?: Record<string, unknown> | null;
  artifacts: ArtifactItem[];
  error?: string | null;
}

const STAGES = [
  'Upload & Parse',
  'JD & Compatibility',
  'Application Context',
  'Strategy Approval',
  'Resume & QA',
  'Final Approval & PDF',
];

export default function ContinuousPipeline() {
  const [token, setToken] = useState('');
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const [companyName, setCompanyName] = useState('');
  const [jobTitle, setJobTitle] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [workflow, setWorkflow] = useState<WorkflowState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !resumeFile) return;
    setLoading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append('resume_pdf', resumeFile);
      formData.append('company_name', companyName);
      formData.append('job_title', jobTitle);
      formData.append('job_description', jobDescription);

      const res = await fetch(`${API_BASE_URL}/workflow/start`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: formData,
      });
      if (!res.ok) throw new Error(await res.text());
      setWorkflow(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start workflow');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmApplication = async (statusValue: string) => {
    if (!workflow || !token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/workflow/confirm-application`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          thread_id: workflow.thread_id,
          execution_id: workflow.execution_id,
          application_id: workflow.application_id,
          master_resume_id: workflow.master_resume_id,
          job_title: workflow.job_title,
          company_name: workflow.company_name,
          job_description: jobDescription,
          application_status: statusValue,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      setWorkflow(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Application confirmation failed');
    } finally {
      setLoading(false);
    }
  };

  const handleStrategyApproval = async (approved: boolean) => {
    if (!workflow || !token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/workflow/approve-strategy`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          thread_id: workflow.thread_id,
          execution_id: workflow.execution_id,
          tailoring_session_id: workflow.tailoring_session_id,
          approved,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      setWorkflow(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Strategy approval failed');
    } finally {
      setLoading(false);
    }
  };

  const handleFinalApproval = async (approved: boolean) => {
    if (!workflow || !token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/workflow/approve-final`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          thread_id: workflow.thread_id,
          execution_id: workflow.execution_id,
          tailoring_session_id: workflow.tailoring_session_id,
          approved,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      setWorkflow(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Final approval failed');
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = async (artifact: ArtifactItem) => {
    if (!token) return;
    const res = await fetch(
      `${API_BASE_URL}/tailoring/artifacts/${artifact.id}/download`,
      { headers: { Authorization: `Bearer ${token}` } }
    );
    if (!res.ok) {
      setError(`Download failed: ${res.statusText}`);
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `tailored_resume.${artifact.artifact_type}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section
      id="continuous-pipeline"
      className="mx-auto max-w-5xl px-4 py-10 space-y-6"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="text-xs font-mono text-accent-secondary uppercase font-semibold">
            Landr Continuous Agentic Pipeline
          </span>
          <h2 className="text-2xl font-extrabold text-white">
            Upload → Analyse → Track → Tailor → Download PDF
          </h2>
        </div>
        <input
          type="password"
          placeholder="Bearer JWT Token"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          className="rounded-lg border border-border-dark bg-[#111113] px-3 py-1.5 text-xs text-white"
        />
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-6 gap-2">
        {STAGES.map((label, idx) => (
          <div
            key={label}
            className="rounded-lg border border-border-dark bg-[#111113]/60 px-3 py-2 text-[11px] font-mono text-text-secondary"
          >
            <span className="text-accent-primary mr-1">0{idx + 1}</span>
            {label}
          </div>
        ))}
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {!workflow && (
        <form
          onSubmit={handleStart}
          className="rounded-xl border border-border-dark bg-[#111113]/60 p-6 space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input
              type="file"
              accept=".pdf"
              onChange={(e) => setResumeFile(e.target.files?.[0] || null)}
              className="rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
            />
            <input
              type="text"
              required
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              placeholder="Company Name (e.g. Acme)"
              className="rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
            />
            <input
              type="text"
              required
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              placeholder="Job Title (e.g. Backend Engineer)"
              className="rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
            />
          </div>
          <textarea
            rows={5}
            required
            value={jobDescription}
            onChange={(e) => setJobDescription(e.target.value)}
            placeholder="Paste target job description..."
            className="w-full rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={loading || !token || !resumeFile}
            className="rounded-lg bg-accent-primary px-5 py-2.5 text-xs font-semibold text-white disabled:opacity-40"
          >
            {loading ? 'Processing...' : 'Start Continuous Workflow'}
          </button>
        </form>
      )}

      {workflow && (
        <div className="rounded-xl border border-border-dark bg-[#111113]/60 p-6 space-y-5">
          <div className="flex flex-wrap gap-4 text-xs font-mono text-text-secondary">
            <span>Thread: {workflow.thread_id}</span>
            <span>Stage: {workflow.current_stage}</span>
            <span>Status: {workflow.status}</span>
            {workflow.compatibility_score > 0 && (
              <span>Compatibility: {workflow.compatibility_score}%</span>
            )}
          </div>

          {workflow.awaiting_action === 'APPLICATION_CONFIRMATION' && (
            <div className="space-y-3">
              <div className="text-sm font-semibold text-white">
                Stage 4 — Landr added {workflow.company_name} ({workflow.job_title}) to
                your tracker. Have you already applied?
              </div>
              <div className="flex flex-wrap gap-2">
                {['NOT_APPLIED', 'APPLIED', 'INTERVIEW', 'OFFER'].map((st) => (
                  <button
                    key={st}
                    type="button"
                    disabled={loading}
                    onClick={() => void handleConfirmApplication(st)}
                    className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white"
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>
          )}

          {workflow.awaiting_action === 'STRATEGY_APPROVAL' && workflow.strategy && (
            <div className="space-y-3">
              <div className="text-sm font-semibold text-white">
                Stage 5 — Review &amp; Approve Tailoring Strategy
              </div>
              <pre className="max-h-64 overflow-auto rounded-lg bg-background p-3 text-[11px] text-text-secondary">
                {JSON.stringify(workflow.strategy, null, 2)}
              </pre>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => void handleStrategyApproval(true)}
                  className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white"
                >
                  Approve Strategy &amp; Generate Resume
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => void handleStrategyApproval(false)}
                  className="rounded-lg border border-border-dark px-4 py-2 text-xs text-text-secondary"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {workflow.awaiting_action === 'FINAL_APPROVAL' &&
            workflow.tailored_resume && (
              <div className="space-y-3">
                <div className="text-sm font-semibold text-white">
                  Stage 7 — Review Tailored Resume &amp; QA Report
                </div>
                <pre className="max-h-64 overflow-auto rounded-lg bg-background p-3 text-[11px] text-text-secondary">
                  {JSON.stringify(
                    {
                      qa_report: workflow.qa_report,
                      tailored_resume: workflow.tailored_resume,
                    },
                    null,
                    2
                  )}
                </pre>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => void handleFinalApproval(true)}
                    className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white"
                  >
                    Approve Final Resume &amp; Compile PDF
                  </button>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => void handleFinalApproval(false)}
                    className="rounded-lg border border-border-dark px-4 py-2 text-xs text-text-secondary"
                  >
                    Reject
                  </button>
                </div>
              </div>
            )}

          {workflow.artifacts.length > 0 && (
            <div className="space-y-2">
              <div className="text-sm font-semibold text-white">
                Stage 8–9 — Validated Resume Artifacts
              </div>
              <div className="flex flex-wrap gap-2">
                {workflow.artifacts.map((art) => (
                  <button
                    key={art.id}
                    type="button"
                    onClick={() => void handleDownload(art)}
                    disabled={art.validation_status !== 'PASSED'}
                    className="rounded-lg border border-border-dark px-4 py-2 text-xs text-white hover:border-accent-primary disabled:opacity-40"
                  >
                    Download .{art.artifact_type} ({art.validation_status})
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
