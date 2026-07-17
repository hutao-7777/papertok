import type { PaperWithQuality, SearchResult, UserStats, Subscription } from "./types";

const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    throw new Error(`API error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

export const api = {
  search: (question: string) =>
    request<SearchResult>("/api/search", {
      method: "POST",
      body: JSON.stringify({ question, source: "arxiv" }),
    }),

  getPaper: (arxivId: string) =>
    request<PaperWithQuality>(`/api/papers/${arxivId}`),

  recordPreference: (arxivId: string, eventType: string, value?: number) =>
    request(`/api/papers/${arxivId}/preference`, {
      method: "POST",
      body: JSON.stringify({ event_type: eventType, value }),
    }),

  getRecommendations: (limit = 20) =>
    request<{ recommendations: { paper: PaperWithQuality; reason: string; strategy: string }[] }>(
      `/api/recommend?limit=${limit}`
    ),

  getSettings: () => request<Record<string, string>>("/api/settings"),
  updateSettings: (settings: Record<string, string>) =>
    request("/api/settings", { method: "PUT", body: JSON.stringify(settings) }),

  testLLM: (apiKey: string) =>
    request<{ ok: boolean; model: string; elapsed_ms: number }>("/api/settings/test-llm", {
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

  exportPapers: (ids: string[], format: "bibtex" | "csv" | "json") =>
    request<Blob>("/api/export", {
      method: "POST",
      body: JSON.stringify({ ids, format }),
    }),
};
