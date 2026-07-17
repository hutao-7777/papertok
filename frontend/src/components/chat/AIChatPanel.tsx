import { useEffect, useRef, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useChat } from "../../hooks/useChat";
import { ChatMessage } from "./ChatMessage";
import { ChatInput } from "./ChatInput";

interface AIChatPanelProps {
  arxivIds: string[];
  selectedIds?: string[];
}

const SUGGESTED_PROMPTS = [
  "帮我分析这些论文的创新点",
  "找出方法最扎实的3篇论文",
  "比较前几篇论文的优缺点",
  "搜索更多相关论文",
];

export function AIChatPanel({ arxivIds, selectedIds }: AIChatPanelProps) {
  const navigate = useNavigate();
  const effectiveIds = selectedIds && selectedIds.length > 0 ? selectedIds : arxivIds;
  const { messages, isStreaming, error, sendMessage, stopStreaming, clearMessages } =
    useChat(effectiveIds);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  const scrollToBottom = useCallback(() => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, isStreaming, scrollToBottom]);

  const handleClear = () => {
    clearMessages();
  };

  const handlePromptClick = (prompt: string) => {
    sendMessage(prompt);
  };

  const handleSend = (content: string) => {
    sendMessage(content);
    // On mobile, keep the panel open after sending
  };

  const handlePaperClick = (arxivId: string) => {
    navigate(`/paper/${arxivId}`);
  };

  // Escape key stops streaming
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isStreaming) {
        stopStreaming();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isStreaming, stopStreaming]);

  // Determine if we're showing the streaming dots
  const lastMessage = messages[messages.length - 1];
  const showStreamingDots =
    isStreaming &&
    lastMessage &&
    lastMessage.role === "assistant" &&
    !lastMessage.content &&
    !lastMessage.toolCall;

  const isEmpty = messages.length === 0;

  const panelContent = (
    <div className="flex flex-col bg-card border-l border-border h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-divider flex-shrink-0">
        <h2 className="font-calligraphy text-[18px] text-accent tracking-wider select-none">
          墨谈
        </h2>
        <div className="flex items-center gap-3">
          {selectedIds && selectedIds.length > 0 && (
            <span className="text-[11px] text-accent-soft font-body">
              已选 {selectedIds.length} 篇
            </span>
          )}
        <button
          onClick={handleClear}
          className="text-[12px] text-tertiary hover:text-accent transition-colors font-body"
        >
          清空
        </button>
        </div>
      </div>

      {/* Messages area */}
      <div
        ref={containerRef}
        className="flex-1 overflow-y-auto px-4 py-3 space-y-3 min-h-0"
      >
        {/* Empty state */}
        {isEmpty && !isStreaming && (
          <div className="flex flex-col items-center justify-center h-full space-y-4 min-h-[300px]">
            <span className="text-[32px] select-none">{"💬"}</span>
            <p className="text-[13px] text-tertiary font-body">向 AI 提问，或使用以下提示</p>
            <div className="flex flex-wrap gap-2 justify-center">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  onClick={() => handlePromptClick(prompt)}
                  className="px-3 py-1.5 border border-border rounded text-[13px] text-secondary
                             hover:border-accent hover:text-accent cursor-pointer transition-colors font-body"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Messages */}
        {messages.map((msg) => (
          <ChatMessage key={msg.id} message={msg} onClickPaper={handlePaperClick} />
        ))}

        {/* Streaming dots indicator */}
        {showStreamingDots && (
          <div className="flex gap-1 px-2 py-1">
            <span
              className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
              style={{ animationDelay: "0ms" }}
            />
            <span
              className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
              style={{ animationDelay: "150ms" }}
            />
            <span
              className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
              style={{ animationDelay: "300ms" }}
            />
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Error */}
      {error && (
        <div className="p-2 mx-4 mb-2 bg-accent/5 border border-accent/30 text-[12px] text-accent font-body flex-shrink-0">
          {error}
        </div>
      )}

      {/* Input */}
      <div className="border-t border-divider px-4 py-3 bg-card flex-shrink-0">
        <ChatInput onSend={handleSend} disabled={isStreaming} isStreaming={isStreaming} onStop={stopStreaming} />
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop panel */}
      <div className="hidden lg:flex lg:flex-col h-full">{panelContent}</div>

      {/* Mobile FAB */}
      <button
        onClick={() => setMobileOpen(true)}
        className="fixed bottom-6 right-6 z-50 lg:hidden w-12 h-12 bg-accent text-white rounded-full
                   shadow-lg flex items-center justify-center text-[20px]
                   hover:bg-accent/90 active:scale-95 transition-all"
        aria-label="打开 AI 对话"
      >
        {"💬"}
      </button>

      {/* Mobile full-screen overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-black/30 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative w-full h-full max-w-lg ml-auto bg-card border-l border-border shadow-lg flex flex-col">
            {/* Mobile header with close */}
            <div className="flex items-center justify-between px-4 py-3 border-b border-divider flex-shrink-0">
              <h2 className="font-calligraphy text-[18px] text-accent tracking-wider select-none">
                墨谈
              </h2>
              <div className="flex items-center gap-3">
                {selectedIds && selectedIds.length > 0 && (
                  <span className="text-[11px] text-accent-soft font-body">
                    已选 {selectedIds.length} 篇
                  </span>
                )}
                <button
                  onClick={handleClear}
                  className="text-[12px] text-tertiary hover:text-accent transition-colors font-body"
                >
                  清空
                </button>
                <button
                  onClick={() => setMobileOpen(false)}
                  className="text-[20px] text-tertiary hover:text-accent transition-colors leading-none"
                  aria-label="关闭对话"
                >
                  {"×"}
                </button>
              </div>
            </div>

            {/* Mobile messages */}
            <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3 min-h-0">
              {isEmpty && !isStreaming && (
                <div className="flex flex-col items-center justify-center h-full space-y-4 min-h-[300px]">
                  <span className="text-[32px] select-none">{"💬"}</span>
                  <p className="text-[13px] text-tertiary font-body">
                    向 AI 提问，或使用以下提示
                  </p>
                  <div className="flex flex-wrap gap-2 justify-center">
                    {SUGGESTED_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        onClick={() => handlePromptClick(prompt)}
                        className="px-3 py-1.5 border border-border rounded text-[13px] text-secondary
                                   hover:border-accent hover:text-accent cursor-pointer transition-colors font-body"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg) => (
                <ChatMessage key={msg.id} message={msg} onClickPaper={handlePaperClick} />
              ))}

              {showStreamingDots && (
                <div className="flex gap-1 px-2 py-1">
                  <span
                    className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
                    style={{ animationDelay: "0ms" }}
                  />
                  <span
                    className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
                    style={{ animationDelay: "150ms" }}
                  />
                  <span
                    className="w-1.5 h-1.5 bg-accent/40 rounded-full animate-bounce"
                    style={{ animationDelay: "300ms" }}
                  />
                </div>
              )}

              <div ref={messagesEndRef} />
            </div>

            {/* Mobile error */}
            {error && (
              <div className="p-2 mx-4 mb-2 bg-accent/5 border border-accent/30 text-[12px] text-accent font-body flex-shrink-0">
                {error}
              </div>
            )}

            {/* Mobile input */}
            <div className="border-t border-divider px-4 py-3 bg-card flex-shrink-0">
              <ChatInput onSend={handleSend} disabled={isStreaming} isStreaming={isStreaming} onStop={stopStreaming} />
            </div>
          </div>
        </div>
      )}
    </>
  );
}
