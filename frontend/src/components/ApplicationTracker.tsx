'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { ApiService } from '../services/api';

interface ApplicationItem {
  id: string;
  company_name: string;
  job_title: string;
  job_location?: string | null;
  job_url?: string | null;
  application_status: string;
  application_date?: string | null;
  last_status_update: string;
  next_action?: string | null;
  notes?: string | null;
}

interface SummaryStats {
  total_opportunities: number;
  applied: number;
  not_applied: number;
  saved: number;
  interview: number;
  offer: number;
  rejected: number;
  pending_responses: number;
}

interface AgentExecutionResult {
  execution_id: string;
  thread_id: string;
  intent: string;
  status: string;
  reply: string;
  clarification_needed: boolean;
  approval_required: boolean;
  tool_used?: string | null;
  verified: boolean;
}

export default function ApplicationTracker() {
  const [token, setToken] = useState<string>('');
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [summary, setSummary] = useState<SummaryStats | null>(null);
  const [search, setSearch] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [agentMessage, setAgentMessage] = useState<string>('');
  const [agentThreadId, setAgentThreadId] = useState<string | undefined>(undefined);
  const [agentLoading, setAgentLoading] = useState<boolean>(false);
  const [agentResult, setAgentResult] = useState<AgentExecutionResult | null>(null);

  const loadTracker = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, string> = {};
      if (search.trim()) params.keyword = search.trim();
      if (statusFilter) params.status = statusFilter;

      const [appsData, summaryData] = await Promise.all([
        ApiService.listApplications(token, params),
        ApiService.getApplicationSummary(token),
      ]);
      setApplications(appsData);
      setSummary(summaryData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load tracker');
    } finally {
      setLoading(false);
    }
  }, [token, search, statusFilter]);

  useEffect(() => {
    if (token) {
      void loadTracker();
    }
  }, [token, loadTracker]);

  const handleAgentSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agentMessage.trim() || !token) return;
    setAgentLoading(true);
    setError(null);
    try {
      const res: AgentExecutionResult = await ApiService.runApplicationAgent(
        agentMessage.trim(),
        token,
        agentThreadId
      );
      setAgentResult(res);
      setAgentThreadId(res.thread_id);
      setAgentMessage('');
      await loadTracker();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Agent request failed');
    } finally {
      setAgentLoading(false);
    }
  };

  const handleExport = async (format: 'csv' | 'xlsx') => {
    if (!token) return;
    try {
      const blob = await ApiService.downloadApplicationsExport(format, token);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `landr_applications.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed');
    }
  };

  return (
    <section
      id="application-tracker-section"
      className="mx-auto max-w-5xl px-4 py-12 border-t border-border-dark space-y-8"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="text-xs font-mono text-accent-secondary uppercase font-semibold">
            Landr Application Manager
          </span>
          <h3 className="text-2xl font-extrabold text-white">Application Tracker</h3>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="password"
            placeholder="Bearer JWT Token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="rounded-lg border border-border-dark bg-[#111113] px-3 py-1.5 text-xs text-white focus:outline-none focus:border-accent-primary"
          />
          <button
            type="button"
            onClick={() => void handleExport('csv')}
            disabled={!token}
            className="rounded-lg border border-border-dark px-3 py-1.5 text-xs text-text-secondary hover:text-white disabled:opacity-40"
          >
            Export CSV
          </button>
          <button
            type="button"
            onClick={() => void handleExport('xlsx')}
            disabled={!token}
            className="rounded-lg border border-border-dark px-3 py-1.5 text-xs text-text-secondary hover:text-white disabled:opacity-40"
          >
            Export XLSX
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 sm:grid-cols-6 gap-3">
          {[
            { label: 'Opportunities', value: summary.total_opportunities },
            { label: 'Applied', value: summary.applied },
            { label: 'Not Applied', value: summary.saved + summary.not_applied },
            { label: 'Interviews', value: summary.interview },
            { label: 'Offers', value: summary.offer },
            { label: 'Rejected', value: summary.rejected },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-border-dark bg-[#111113]/60 p-4"
            >
              <div className="text-xs text-text-secondary">{stat.label}</div>
              <div className="text-xl font-bold text-white mt-1">{stat.value}</div>
            </div>
          ))}
        </div>
      )}

      <form onSubmit={handleAgentSubmit} className="space-y-3 rounded-xl border border-border-dark bg-[#111113]/60 p-4">
        <div className="text-xs font-mono text-accent-primary uppercase">
          Natural-Language Application Agent
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            value={agentMessage}
            onChange={(e) => setAgentMessage(e.target.value)}
            placeholder='e.g. "I applied to Google Software Engineer yesterday" or "Show jobs I have not applied to"'
            className="flex-1 rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white focus:outline-none focus:border-accent-primary"
          />
          <button
            type="submit"
            disabled={agentLoading || !token}
            className="rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white disabled:opacity-40"
          >
            {agentLoading ? 'Running...' : 'Ask Landr'}
          </button>
        </div>

        {agentResult && (
          <div className="rounded-lg border border-border-dark bg-background/70 p-3 space-y-2 text-xs">
            <div className="text-white">{agentResult.reply}</div>
            <div className="flex flex-wrap gap-3 text-[11px] font-mono text-text-secondary">
              <span>Intent: {agentResult.intent}</span>
              {agentResult.tool_used && <span>Tool: {agentResult.tool_used}</span>}
              <span>Status: {agentResult.status}</span>
              <span>Verified: {agentResult.verified ? 'Yes' : 'No'}</span>
            </div>
          </div>
        )}
      </form>

      <div className="flex flex-col sm:flex-row gap-3">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search company, role, or notes..."
          className="flex-1 rounded-lg border border-border-dark bg-[#111113] px-3 py-2 text-xs text-white"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-border-dark bg-[#111113] px-3 py-2 text-xs text-white"
        >
          <option value="">All Statuses</option>
          <option value="SAVED">SAVED</option>
          <option value="NOT_APPLIED">NOT_APPLIED</option>
          <option value="APPLIED">APPLIED</option>
          <option value="ASSESSMENT">ASSESSMENT</option>
          <option value="INTERVIEW">INTERVIEW</option>
          <option value="OFFER">OFFER</option>
          <option value="REJECTED">REJECTED</option>
          <option value="WITHDRAWN">WITHDRAWN</option>
          <option value="EXPIRED">EXPIRED</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-xl border border-border-dark">
        <table className="w-full text-left text-xs">
          <thead className="bg-[#111113] text-text-secondary font-mono uppercase">
            <tr>
              <th className="px-4 py-3">Company</th>
              <th className="px-4 py-3">Role</th>
              <th className="px-4 py-3">Location</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Applied</th>
              <th className="px-4 py-3">Next Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-dark">
            {loading ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-text-secondary">
                  Loading applications...
                </td>
              </tr>
            ) : applications.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-text-secondary">
                  {token ? 'No tracked applications found.' : 'Enter your Bearer JWT token to load your tracker.'}
                </td>
              </tr>
            ) : (
              applications.map((app) => (
                <tr key={app.id} className="hover:bg-[#111113]/40">
                  <td className="px-4 py-3 font-medium text-white">{app.company_name}</td>
                  <td className="px-4 py-3 text-text-secondary">{app.job_title}</td>
                  <td className="px-4 py-3 text-text-secondary">{app.job_location || '—'}</td>
                  <td className="px-4 py-3 font-mono text-accent-secondary">{app.application_status}</td>
                  <td className="px-4 py-3 text-text-secondary">
                    {app.application_date ? app.application_date.slice(0, 10) : '—'}
                  </td>
                  <td className="px-4 py-3 text-text-secondary">{app.next_action || '—'}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
