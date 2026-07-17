import { useState, useEffect, useRef } from "react";
import type { SSEEvent } from "../lib/types";
import { BASE_URL } from "../lib/api";

interface UseSSEResult {
  events: SSEEvent[];
  isConnected: boolean;
  done: boolean;
  error: string | null;
}

export function useSSE(url: string | null, body: unknown, nonce?: number): UseSSEResult {
  const [events, setEvents] = useState<SSEEvent[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const eventsRef = useRef<SSEEvent[]>([]);
  // body is consumed only when a new stream starts (url/nonce change), so it
  // stays in a ref and out of the effect deps.
  const bodyRef = useRef(body);
  bodyRef.current = body;

  useEffect(() => {
    if (!url) return;

    setEvents([]);
    eventsRef.current = [];
    setIsConnected(false);
    setDone(false);
    setError(null);

    const controller = new AbortController();

    void (async () => {
      try {
        const res = await fetch(`${BASE_URL}${url}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(bodyRef.current),
          signal: controller.signal,
        });

        if (!res.ok) {
          let detail = `HTTP ${res.status}`;
          try {
            const errBody = await res.json();
            if (errBody && typeof errBody.detail === "string") detail = errBody.detail;
          } catch { /* non-JSON error body, keep default message */ }
          throw new Error(detail);
        }

        setIsConnected(true);
        const reader = res.body?.getReader();
        if (!reader) throw new Error("响应流不可用");

        const decoder = new TextDecoder();
        let buffer = "";
        let currentType = "";

        while (true) {
          const { done: streamDone, value } = await reader.read();
          if (streamDone) break;

          buffer += decoder.decode(value, { stream: true });

          // Parse SSE lines
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";
          for (const line of lines) {
            if (line.startsWith("event: ")) {
              currentType = line.slice(7);
            } else if (line.startsWith("data: ")) {
              try {
                const data: Record<string, unknown> = JSON.parse(line.slice(6));
                const evt: SSEEvent = { type: currentType as SSEEvent["type"], data };
                eventsRef.current = [...eventsRef.current, evt];
                setEvents([...eventsRef.current]);
              } catch {
                // skip malformed JSON; don't let a stale event type bleed
                // into the next data line
              }
              currentType = "";
            }
          }
        }
        setDone(true);
      } catch (e: unknown) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "连接失败");
      } finally {
        setIsConnected(false);
      }
    })();

    return () => controller.abort();
  }, [url, nonce]);

  return { events, isConnected, done, error };
}
