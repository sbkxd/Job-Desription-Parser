import {
  JobIntelligenceReport,
  ResumeIntelligenceReport,
  CompatibilityReport,
  ResumeOptimizationReport
} from '../types';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

export class ApiService {
  /**
   * Run parser pipeline on a job description URL
   */
  static async analyzeUrl(url: string): Promise<JobIntelligenceReport> {
    const response = await fetch(`${API_BASE_URL}/pipeline/run/url`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ url }),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(errorData.detail || `Server returned ${response.status}: ${response.statusText}`);
    }

    return response.json();
  }

  /**
   * Run parser pipeline on an uploaded PDF job description file
   */
  static async analyzeFile(file: File): Promise<JobIntelligenceReport> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(`${API_BASE_URL}/pipeline/run/upload`, {
      method: 'POST',
      body: formData,
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(errorData.detail || `Server returned ${response.status}: ${response.statusText}`);
    }

    return response.json();
  }

  /**
   * Analyze an uploaded resume PDF file
   */
  static async analyzeResume(file: File): Promise<ResumeIntelligenceReport> {
    const formData = new FormData();
    formData.append('file', file);

    const response = await fetch(`${API_BASE_URL}/resume/analyze`, {
      method: 'POST',
      body: formData,
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(errorData.detail || `Resume parsing failed: ${errorData.detail || response.statusText}`);
    }

    return response.json();
  }

  /**
   * Run compatibility analysis on pre-parsed resume and job reports
   */
  static async analyzeCompatibility(
    resume: ResumeIntelligenceReport,
    job: JobIntelligenceReport
  ): Promise<CompatibilityReport> {
    const response = await fetch(`${API_BASE_URL}/compatibility/analyze`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ resume, job }),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(errorData.detail || `Compatibility evaluation failed: ${response.statusText}`);
    }

    return response.json();
  }

  /**
   * Run recommendations engine on pre-parsed resume and job reports
   */
  static async getRecommendations(
    resume: ResumeIntelligenceReport,
    job: JobIntelligenceReport
  ): Promise<ResumeOptimizationReport> {
    const response = await fetch(`${API_BASE_URL}/resume/recommendations`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ resume, job }),
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(errorData.detail || `Optimization advisory failed: ${response.statusText}`);
    }

    return response.json();
  }

  /**
   * Check connection and health of backend
   */
  static async checkHealth(): Promise<{ status: string; environment: string }> {
    const response = await fetch(`${API_BASE_URL}/health`, {
      method: 'GET',
    });

    if (!response.ok) {
      throw new Error('Backend is unreachable or unhealthy');
    }

    return response.json();
  }

  static async listApplications(token?: string, params?: Record<string, string>) {
    const query = params ? '?' + new URLSearchParams(params).toString() : '';
    const headers: Record<string, string> = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const response = await fetch(`${API_BASE_URL}/applications${query}`, {
      headers,
      credentials: 'include',
    });
    if (!response.ok) throw new Error(`Failed to fetch applications: ${response.statusText}`);
    return response.json();
  }

  static async getApplicationSummary(token?: string) {
    const headers: Record<string, string> = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const response = await fetch(`${API_BASE_URL}/applications/summary`, {
      headers,
      credentials: 'include',
    });
    if (!response.ok) throw new Error(`Failed to fetch summary: ${response.statusText}`);
    return response.json();
  }

  static async updateApplicationStatus(
    id: string,
    newStatus: string,
    token?: string,
    notes?: string
  ) {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const response = await fetch(`${API_BASE_URL}/applications/${id}/status`, {
      method: 'PATCH',
      headers,
      credentials: 'include',
      body: JSON.stringify({ new_status: newStatus, notes }),
    });
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(err.detail || 'Status update failed');
    }
    return response.json();
  }

  static async runApplicationAgent(message: string, token?: string, threadId?: string) {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const response = await fetch(`${API_BASE_URL}/applications/agent`, {
      method: 'POST',
      headers,
      credentials: 'include',
      body: JSON.stringify({ message, thread_id: threadId }),
    });
    if (!response.ok) {
      const err = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(err.detail || 'Agent request failed');
    }
    return response.json();
  }

  static async downloadApplicationsExport(format: 'csv' | 'xlsx', token?: string) {
    const headers: Record<string, string> = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const response = await fetch(`${API_BASE_URL}/applications/export/${format}`, {
      headers,
      credentials: 'include',
    });
    if (!response.ok) throw new Error(`Export failed: ${response.statusText}`);
    return response.blob();
  }
}
