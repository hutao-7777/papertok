import { useState, useRef, useCallback } from "react";
import type { ChatMessage, PaperWithQuality } from "../lib/types";
import { BASE_URL } from "../lib/api";

interface UseChatReturn {
  messages: ChatMessage[];
  isStreaming: boolean;
  isProcessing: boolean;
  error: string | null;
  sendMessage: (content: string) => void;
  stopStreaming: () => void;
  clearMessages: () => void;
}

export function useChat(arxivIds: string[] = []): UseChatReturn {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const msgIdRef = useRef(0);

  const generateId = () => `msg_${Date.now()}_${++msgIdRef.current}`;

  const sendMessage = useCallback((content: string) => {
    // Abort any existing stream
    if (abortRef.current) abortRef.current.abort();

    const userMsg: ChatMessage = {
      id: generateId(),
      role: "user",
      content,
      timestamp: Date.now(),
    };

    const assistantMsg: ChatMessage = {
      id: generateId(),
      role: "assistant",
      content: "",
      timestamp: Date.now(),
    };

    setMessages(prev => [...prev, userMsg, assistantMsg]);
    setIsStreaming(true);
    setError(null);

    const controller = new AbortController();
    abortRef.current = controller;

    // Build message history for the API (only user/assistant roles)
    const apiMessages = [...messages, userMsg].map(m => ({
      role: m.role,
      content: m.content,
    }));

    void (async () => {
      try {
        const res = await fetch(`${BASE_URL}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ messages: apiMessages, arxiv_ids: arxivIds }),
          signal: controller.signal,
        });

        if (!res.ok) {
          let detail = `HTTP ${res.status}`;
          try {
            const errBody = await res.json();
            if (errBody && typeof errBody.detail === "string") detail = errBody.detail;
          } catch { /* ignore */ }
          throw new Error(detail);
        }

        const reader = res.body?.getReader();
        if (!reader) throw new Error("响应流不可用");

        const decoder = new TextDecoder();
        let buffer = "";
        let currentType = "";
        let accumulatedContent = "";

        while (true) {
          const { done: streamDone, value } = await reader.read();
          if (streamDone) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (const line of lines) {
            if (line.startsWith("event: ")) {
              currentType = line.slice(7).trim();
            } else if (line.startsWith("data: ")) {
              try {
                const data = JSON.parse(line.slice(6));

                if (currentType === "text_delta" && data.content) {
                  accumulatedContent += data.content;
                  // Hide pseudo tool-call markup from the rendered bubble.
                  const displayContent = accumulatedContent
                    .replace(/\[TOOL:[^\]]*\][\s\S]*?\[\/TOOL\]/g, "")
                    .replace(/\[TOOL:[\s\S]*$/, "")
                    .trim();
                  setMessages(prev => {
                    const updated = [...prev];
                    const last = updated[updated.length - 1];
                    if (last && last.role === "assistant") {
                      updated[updated.length - 1] = { ...last, content: displayContent };
                    }
                    return updated;
                  });
                } else if (currentType === "tool_call") {
                  setIsProcessing(true);
                  setMessages(prev => {
                    const updated = [...prev];
                    const last = updated[updated.length - 1];
                    if (last && last.role === "assistant") {
                      updated[updated.length - 1] = {
                        ...last,
                        toolCall: { tool: data.tool, args: data.args },
                      };
                    }
                    return updated;
                  });
                } else if (currentType === "tool_result") {
                  setIsProcessing(false);
                  const papers = data.result?.papers as PaperWithQuality[] | undefined;
                  setMessages(prev => {
                    const updated = [...prev];
                    const last = updated[updated.length - 1];
                    if (last && last.role === "assistant") {
                      updated[updated.length - 1] = {
                        ...last,
                        toolResult: {
                          tool: data.tool,
                          result: { ...data.result, papers },
                        },
                      };
                    }
                    return updated;
                  });
                } else if (currentType === "error") {
                  setError(typeof data.message === "string" ? data.message : "聊天出错");
                }
              } catch {
                // skip malformed JSON
              }
              currentType = "";
            }
          }
        }
      } catch (e: unknown) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setError(e instanceof Error ? e.message : "连接失败");
        // Remove empty assistant message on error
        setMessages(prev => {
          const last = prev[prev.length - 1];
          if (last && last.role === "assistant" && !last.content && !last.toolCall) {
            return prev.slice(0, -1);
          }
          return prev;
        });
      } finally {
        setIsStreaming(false);
        setIsProcessing(false);
      }
    })();
  }, [messages, arxivIds]);

  const stopStreaming = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
    // Append "[已中断]" to the assistant's partial content if it has any
    setMessages(prev => {
      const updated = [...prev];
      const last = updated[updated.length - 1];
      if (last && last.role === "assistant" && last.content) {
        updated[updated.length - 1] = { ...last, content: last.content + " [已中断]" };
      }
      return updated;
    });
    setIsStreaming(false);
    setIsProcessing(false);
  }, []);

  const clearMessages = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
    setMessages([]);
    setIsStreaming(false);
    setIsProcessing(false);
    setError(null);
  }, []);

  return { messages, isStreaming, isProcessing, error, sendMessage, stopStreaming, clearMessages };
}
