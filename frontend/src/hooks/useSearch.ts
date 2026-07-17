import { useState, useCallback } from "react";
import type { SearchResult } from "../lib/types";
import { useSSE } from "./useSSE";

export function useSearch() {
  const [results, setResults] = useState<SearchResult | null>(null);
  const [sseUrl, setSseUrl] = useState<string | null>(null);
  const [sseBody, setSseBody] = useState<unknown>(null);
  const { events, isConnected, error } = useSSE(sseUrl, sseBody);

  const search = useCallback((question: string) => {
    setResults(null);
    setSseUrl("/api/search/stream");
    setSseBody({ question, source: "arxiv" });
  }, []);

  // Extract final result from events
  const resultEvent = events.find(e => e.type === "result");
  if (resultEvent && !results) {
    setResults(resultEvent.data as unknown as SearchResult);
  }

  const logMessages = events.filter(e => e.type === "log");
  const stageEvents = events.filter(e => e.type === "stage");

  return { results, isSearching: isConnected && !results, logMessages, stageEvents, error, search };
}
