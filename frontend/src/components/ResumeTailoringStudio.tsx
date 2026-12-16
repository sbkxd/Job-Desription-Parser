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

interface TailoringSession {
  id: string;
  status: string;
  current_stage: string;
  strategy_approval_status: string;
  final_approval_status: string;
  strategy?: Record<string, unknown> | null;
  tailored_resume?: Record<string, unknown> | null;
  qa_report?: Record<string, unknown> | null;
  artifacts: ArtifactItem[];
}

export default function ResumeTailoringStudio() {
  const [token, setToken] = useState('');
  const [masterResumeId, setMasterResumeId] = useState('master-resume-1');
  const [jobTitle, setJobTitle] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [resumeText, setResumeText] = useState('');
  const [session, setSession] = useState<TailoringSession | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const authHeaders = (): Record<string, string> => ({
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  });

  const handleStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/tailoring/sessions`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          master_resume_id: masterResumeId,
          job_title: jobTitle || 'Target Role',
          job_description_text: jobDescription,
          resume_text: resumeText,
        }),
      });
      if (!res.ok) throw new Error(await res.text());
      setSession(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start tailoring');
    } finally {
      setLoading(false);
    }
  };

  const handleStrategyDecision = async (approved: boolean) => {
    if (!session || !token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `${API_BASE_URL}/tailoring/sessions/${session.id}/strategy/approve`,
        {
          method: 'POST',
          headers: authHeaders(),
          body: JSON.stringify({ approved }),
        }
      );
      if (!res.ok) throw new Error(await res.text());
      setSession(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Strategy decision failed');
    } finally {
      setLoading(false);
    }
  };

  const handleFinalDecision = async (approved: boolean) => {
    if (!session || !token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `${API_BASE_URL}/tailoring/sessions/${session.id}/final/approve`,
        {
          method: 'POST',
          headers: authHeaders(),
          body: JSON.stringify({ approved }),
        }
      );
      if (!res.ok) throw new Error(await res.text());
      setSession(await res.json());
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
      id="resume-tailoring-studio"
      className="mx-auto max-w-5xl px-4 py-12 border-t border-border-dark space-y-6"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="text-xs font-mono text-accent-secondary uppercase font-semibold">
            Landr Resume Tailoring Studio
          </span>
          <h3 className="text-2xl font-extrabold text-white">
            Evidence-Backed Resume Tailoring
          </h3>
        </div>
        <input
          type="password"
          placeholder="Bearer JWT Token"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          className="rounded-lg border border-border-dark bg-[#111113] px-3 py-1.5 text-xs text-white"
        />
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {!session && (
        <form
          onSubmit={handleStart}
          className="rounded-xl border border-border-dark bg-[#111113]/60 p-5 space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              value={masterResumeId}
              onChange={(e) => setMasterResumeId(e.target.value)}
              placeholder="Master Resume ID"
              className="rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
            />
            <input
              type="text"
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              placeholder="Target Job Title"
              className="rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
            />
          </div>
          <textarea
            rows={4}
            value={resumeText}
            onChange={(e) => setResumeText(e.target.value)}
            placeholder="Paste master resume text (each line becomes an immutable ResumeFact)..."
            className="w-full rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
          />
          <textarea
            rows={4}
            value={jobDescription}
            onChange={(e) => setJobDescription(e.target.value)}
            placeholder="Paste target job description..."
            className="w-full rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={loading || !token}
            className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white disabled:opacity-40"
          >
            {loading ? 'Running Strategist...' : 'Start Tailoring'}
          </button>
        </form>
      )}

      {session && (
        <div className="rounded-xl border border-border-dark bg-[#111113]/60 p-5 space-y-4">
          <div className="flex flex-wrap gap-3 text-xs font-mono text-text-secondary">
            <span>Status: {session.status}</span>
            <span>Stage: {session.current_stage}</span>
            <span>Strategy: {session.strategy_approval_status}</span>
            <span>Final: {session.final_approval_status}</span>
          </div>

          {session.strategy && session.status === 'WAITING_STRATEGY_APPROVAL' && (
            <div className="space-y-3">
              <div className="text-xs font-semibold text-white">
                Approval A — Review Tailoring Strategy
              </div>
              <pre className="max-h-64 overflow-auto rounded-lg bg-background p-3 text-[11px] text-text-secondary">
                {JSON.stringify(session.strategy, null, 2)}
              </pre>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void handleStrategyDecision(true)}
                  disabled={loading}
                  className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white"
                >
                  Approve Strategy &amp; Generate
                </button>
                <button
                  type="button"
                  onClick={() => void handleStrategyDecision(false)}
                  disabled={loading}
                  className="rounded-lg border border-border-dark px-4 py-2 text-xs text-text-secondary"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {session.tailored_resume && session.status === 'WAITING_FINAL_APPROVAL' && (
            <div className="space-y-3">
              <div className="text-xs font-semibold text-white">
                Approval B — Review Tailored Resume &amp; QA Report
              </div>
              <pre className="max-h-64 overflow-auto rounded-lg bg-background p-3 text-[11px] text-text-secondary">
                {JSON.stringify(
                  { qa_report: session.qa_report, tailored_resume: session.tailored_resume },
                  null,
                  2
                )}
              </pre>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void handleFinalDecision(true)}
                  disabled={loading}
                  className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white"
                >
                  Approve &amp; Generate Artifacts
                </button>
                <button
                  type="button"
                  onClick={() => void handleFinalDecision(false)}
                  disabled={loading}
                  className="rounded-lg border border-border-dark px-4 py-2 text-xs text-text-secondary"
                >
                  Reject
                </button>
              </div>
            </div>
          )}

          {session.artifacts.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-semibold text-white">Validated Artifacts</div>
              <div className="flex flex-wrap gap-2">
                {session.artifacts.map((art) => (
                  <button
                    key={art.id}
                    type="button"
                    onClick={() => void handleDownload(art)}
                    disabled={art.validation_status !== 'PASSED'}
                    className="rounded-lg border border-border-dark px-3 py-1.5 text-xs text-white hover:border-accent-primary disabled:opacity-40"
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
