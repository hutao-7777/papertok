import { useState, useCallback, useEffect, useRef } from "react";
import type { PaperWithQuality } from "../lib/types";
import { useSSE } from "./useSSE";

interface SearchResultPayload {
  ranked: PaperWithQuality[];
  total: number;
  iterations: number;
  query: string;
}

export function useSearch() {
  const [results, setResults] = useState<SearchResultPayload | null>(null);
  const [sseUrl, setSseUrl] = useState<string | null>(null);
  const [sseBody, setSseBody] = useState<unknown>(null);
  const [nonce, setNonce] = useState(0);
  const [localError, setLocalError] = useState<string | null>(null);
  const { events, isConnected, done, error: sseError } = useSSE(sseUrl, sseBody, nonce);
  const processedRef = useRef(false);

  const search = useCallback((question: string, aiMode = false) => {
    setResults(null);
    setLocalError(null);
    processedRef.current = false;
    setSseUrl(aiMode ? "/api/search/ai/stream" : "/api/search/stream");
    setSseBody({ question, source: "arxiv" });
    // A fresh nonce re-triggers the stream even for a repeated question.
    setNonce(Date.now());
  }, []);

  // Extract final result from events (useEffect avoids render-body setState anti-pattern)
  useEffect(() => {
    if (processedRef.current) return;

    // Use last result event: the first one may be incomplete, the last one
    // carries the full payload including the ranked array.
    const resultEvent = events.findLast(e => e.type === "result");
    if (!resultEvent) return;

    const data = resultEvent.data;
    const ranked = Array.isArray(data.ranked) ? (data.ranked as PaperWithQuality[]) : [];
    setResults({
      ranked,
      total: typeof data.total === "number" ? data.total : ranked.length,
      iterations: typeof data.iterations === "number" ? data.iterations : 0,
      query: typeof data.query === "string" ? data.query : "",
    });

    processedRef.current = true;
  }, [events]);

  // Surface backend error events and interrupted streams as errors.
  useEffect(() => {
    if (processedRef.current) return;

    const errorEvent = events.findLast(e => e.type === "error");
    if (errorEvent) {
      const message = errorEvent.data.message;
      setLocalError(typeof message === "string" ? message : "搜索失败");
      processedRef.current = true;
      return;
    }

    if (done && !events.some(e => e.type === "result")) {
      setLocalError("搜索中断：未收到结果，请检查网络或 API Key 配置");
      processedRef.current = true;
    }
  }, [events, done]);

  const logMessages = events.filter(e => e.type === "log");
  const stageEvents = events.filter(e => e.type === "stage");

  const error = localError ?? sseError;
  return { results, isSearching: isConnected && !results && !error, logMessages, stageEvents, error, search };
}
