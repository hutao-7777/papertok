import type { PaperWithQuality, Recommendation, UserStats, Subscription } from "./types";

export const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = `API error: ${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch { /* non-JSON error body, keep default message */ }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  getPaper: (arxivId: string) =>
    request<PaperWithQuality>(`/api/papers/${encodeURIComponent(arxivId)}`),

  getSimilarPapers: (arxivId: string) =>
    request<{ similar: PaperWithQuality[] }>(`/api/papers/${encodeURIComponent(arxivId)}/similar`),

  recordPreference: (arxivId: string, eventType: string, value?: number) =>
    request(`/api/papers/${encodeURIComponent(arxivId)}/preference`, {
      method: "POST",
      body: JSON.stringify({ event_type: eventType, value }),
    }),

  getRecommendations: (limit = 20) =>
    request<Recommendation[]>(`/api/recommend?limit=${limit}`),

  getSettings: () => request<Record<string, string>>("/api/settings"),
  updateSettings: (settings: Record<string, string>) =>
    request("/api/settings", { method: "PUT", body: JSON.stringify(settings) }),

  testLLM: (apiKey: string) =>
    request<{ ok: boolean; model?: string; elapsed_ms?: number }>("/api/settings/test-llm", {
      method: "POST",
      body: JSON.stringify({ api_key: apiKey }),
    }),

  getStats: () => request<UserStats>("/api/stats"),

  getSubscriptions: () => request<Subscription[]>("/api/subscriptions"),

  createSubscription: (data: Partial<Subscription>) =>
    request<{ id: number }>("/api/subscriptions", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  deleteSubscription: (id: number) =>
    request(`/api/subscriptions/${id}`, { method: "DELETE" }),

  updateSubscription: (id: number, data: Record<string, unknown>) =>
    request(`/api/subscriptions/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  exportPapers: async (ids: string[], format: "bibtex" | "csv" | "json"): Promise<Blob> => {
    const res = await fetch(`${BASE_URL}/api/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, format }),
    });
    if (!res.ok) {
      let detail = `API error: ${res.status} ${res.statusText}`;
      try {
        const body = await res.json();
        if (body && typeof body.detail === "string") detail = body.detail;
      } catch { /* non-JSON error body, keep default message */ }
      throw new Error(detail);
    }
    return res.blob();
  },

  getSearchHistory: () =>
    request<{ id: number; question: string; created_at: string }[]>("/api/search/history"),

  qualityScore: (question: string, arxivIds: string[]) =>
    request<{ ranked: PaperWithQuality[] }>("/api/search/quality-score", {
      method: "POST",
      body: JSON.stringify({ question, arxiv_ids: arxivIds }),
    }),

  searchMore: (question: string, page: number) =>
    request<{ ranked: PaperWithQuality[]; total: number; page: number; has_more: boolean }>(
      "/api/search/more",
      {
        method: "POST",
        body: JSON.stringify({ question, source: "arxiv", page }),
      },
    ),

  chatStreamUrl: "/api/chat",

  clearPreferences: () =>
    request<{ ok: boolean; deleted: number }>("/api/settings/clear-preferences", {
      method: "POST",
    }),

  translateTitles: (titles: { arxiv_id: string; title: string }[]) =>
    request<{ translations: Record<string, string> }>("/api/search/translate-titles", {
      method: "POST",
      body: JSON.stringify({ titles }),
    }),
};
