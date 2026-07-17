import { useState, useEffect, useRef } from "react";

interface SSEEvent {
  type: string;
  data: Record<string, unknown>;
}

interface UseSSEResult {
  events: SSEEvent[];
  isConnected: boolean;
  error: string | null;
}

export function useSSE(url: string | null, body: unknown): UseSSEResult {
  const [events, setEvents] = useState<SSEEvent[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const eventsRef = useRef<SSEEvent[]>([]);

  useEffect(() => {
    if (!url) return;

    setEvents([]);
    eventsRef.current = [];
    setIsConnected(false);
    setError(null);

    const controller = new AbortController();

    void (async () => {
      try {
        const baseUrl = import.meta.env.VITE_API_URL || "http://localhost:8000";
        const res = await fetch(`${baseUrl}${url}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal: controller.signal,
        });

        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        setIsConnected(true);
        const reader = res.body?.getReader();
        if (!reader) return;

        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });

          // Parse SSE lines
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          let currentType = "";
          for (const line of lines) {
            if (line.startsWith("event: ")) {
              currentType = line.slice(7);
            } else if (line.startsWith("data: ")) {
              try {
                const data: Record<string, unknown> = JSON.parse(line.slice(6));
                const evt = { type: currentType, data };
                eventsRef.current = [...eventsRef.current, evt];
                setEvents([...eventsRef.current]);
                currentType = "";
              } catch { /* skip malformed JSON */ }
            }
          }
        }
      } catch (e: unknown) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "连接失败");
      } finally {
        setIsConnected(false);
      }
    })();

    return () => controller.abort();
  }, [url, JSON.stringify(body)]);

  return { events, isConnected, error };
}
