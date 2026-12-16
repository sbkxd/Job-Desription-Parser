'use client';

import React, { useCallback, useEffect, useState } from 'react';

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

interface AuthGateProps {
  children: React.ReactNode;
}

export default function AuthGate({ children }: AuthGateProps) {
  const [userId, setUserId] = useState<string | null>(null);
  const [checking, setChecking] = useState(true);
  const [loginInput, setLoginInput] = useState('');
  const [passwordInput, setPasswordInput] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const checkSession = useCallback(async () => {
    setChecking(true);
    try {
      const res = await fetch(`${API_BASE_URL}/auth/me`, {
        credentials: 'include',
      });
      if (res.ok) {
        const data = await res.json();
        setUserId(data.user_id);
      } else {
        setUserId(null);
      }
    } catch {
      setUserId(null);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void checkSession();
  }, [checkSession]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!loginInput.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          user_id: loginInput.trim(),
          password: passwordInput,
        }),
      });
      if (!res.ok) {
        throw new Error(await res.text());
      }
      const data = await res.json();
      setUserId(data.user_id);
      setLoginInput('');
      setPasswordInput('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogout = async () => {
    await fetch(`${API_BASE_URL}/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    });
    setUserId(null);
  };

  if (checking) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-10 text-xs font-mono text-text-secondary">
        Checking session...
      </div>
    );
  }

  if (!userId) {
    return (
      <section className="mx-auto max-w-md px-4 py-12">
        <form
          onSubmit={handleLogin}
          className="rounded-xl border border-border-dark bg-[#111113]/80 p-6 space-y-4"
        >
          <div>
            <span className="text-xs font-mono text-accent-secondary uppercase font-semibold">
              Landr Authentication
            </span>
            <h2 className="text-xl font-bold text-white mt-1">Sign in to Landr</h2>
            <p className="text-xs text-text-secondary mt-1">
              Your session is stored in an HttpOnly cookie and persists across
              browser refreshes.
            </p>
          </div>
          {error && (
            <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">
              {error}
            </div>
          )}
          <input
            type="text"
            required
            value={loginInput}
            onChange={(e) => setLoginInput(e.target.value)}
            placeholder="User ID (e.g. admin@landr.local)"
            className="w-full rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
          />
          <input
            type="password"
            required
            value={passwordInput}
            onChange={(e) => setPasswordInput(e.target.value)}
            placeholder="Password"
            className="w-full rounded-lg border border-border-dark bg-background px-3 py-2 text-xs text-white"
          />
          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-accent-primary px-4 py-2 text-xs font-semibold text-white disabled:opacity-40"
          >
            {submitting ? 'Signing in...' : 'Sign In'}
          </button>
        </form>
      </section>
    );
  }

  return (
    <div>
      <div className="mx-auto max-w-5xl px-4 pt-4 flex items-center justify-end gap-3 text-xs">
        <span className="font-mono text-text-secondary">
          Signed in as <strong className="text-white">{userId}</strong>
        </span>
        <button
          type="button"
          onClick={() => void handleLogout()}
          className="rounded-lg border border-border-dark px-3 py-1 text-xs text-text-secondary hover:text-white"
        >
          Sign Out
        </button>
      </div>
      {children}
    </div>
  );
}
