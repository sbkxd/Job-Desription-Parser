'use client';

import React, { useCallback, useEffect, useState } from 'react';

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

interface ExecutionRecord {
  id: string;
  thread_id: string;
  agent_name: string;
  task_type: string;
  status: string;
  start_time: string;
  completion_time?: string | null;
  duration_ms?: number | null;
  error_summary?: string | null;
}

export default function AgentActivity() {
  const [token, setToken] = useState('');
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadExecutions = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/orchestration/executions`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error(`Failed to fetch executions: ${res.statusText}`);
      setExecutions(await res.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load agent activity');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (token) {
      void loadExecutions();
    }
  }, [token, loadExecutions]);

  return (
    <section
      id="agent-activity-section"
      className="mx-auto max-w-5xl px-4 py-12 border-t border-border-dark space-y-6"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <span className="text-xs font-mono text-accent-secondary uppercase font-semibold">
            Landr Execution Monitor
          </span>
          <h3 className="text-2xl font-extrabold text-white">Agent Activity</h3>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="password"
            placeholder="Bearer JWT Token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            className="rounded-lg border border-border-dark bg-[#111113] px-3 py-1.5 text-xs text-white"
          />
          <button
            type="button"
            onClick={() => void loadExecutions()}
            disabled={!token || loading}
            className="rounded-lg border border-border-dark px-3 py-1.5 text-xs text-text-secondary hover:text-white disabled:opacity-40"
          >
            {loading ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
          {error}
        </div>
      )}

      <div className="overflow-x-auto rounded-xl border border-border-dark">
        <table className="w-full text-left text-xs">
          <thead className="bg-[#111113] text-text-secondary font-mono uppercase">
            <tr>
              <th className="px-4 py-3">Agent</th>
              <th className="px-4 py-3">Task</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Started</th>
              <th className="px-4 py-3">Duration</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-dark">
            {executions.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-text-secondary">
                  {token
                    ? 'No agent executions recorded yet.'
                    : 'Enter your Bearer JWT token to view live agent activity.'}
                </td>
              </tr>
            ) : (
              executions.map((ex) => (
                <tr key={ex.id} className="hover:bg-[#111113]/40">
                  <td className="px-4 py-3 font-medium text-white">{ex.agent_name}</td>
                  <td className="px-4 py-3 text-text-secondary">{ex.task_type}</td>
                  <td className="px-4 py-3 font-mono text-accent-secondary">
                    {ex.status}
                  </td>
                  <td className="px-4 py-3 text-text-secondary">
                    {ex.start_time.slice(0, 19).replace('T', ' ')}
                  </td>
                  <td className="px-4 py-3 text-text-secondary">
                    {ex.duration_ms != null ? `${Math.round(ex.duration_ms)} ms` : '—'}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
