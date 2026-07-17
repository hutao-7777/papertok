import { useNavigate } from "react-router-dom";
import type { ChatMessage as ChatMessageType } from "../../lib/types";

interface ChatMessageProps {
  message: ChatMessageType;
  onClickPaper?: (arxivId: string) => void;
}

/** Simple markdown-to-HTML converter — handles bold, lists, code, paragraphs. */
function formatContent(text: string): string {
  let html = text
    // Code spans — must run before bold so backticks inside bold don't conflict
    .replace(/`([^`]+)`/g, '<code class="font-mono text-[12px] bg-input px-1 rounded">$1</code>')
    // Bold
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    // Unordered list items — lines starting with "- " or "* "
    .replace(/^[-*]\s+(.+)$/gm, '<li class="ml-3 list-disc">$1</li>')
    // Paragraphs — double newlines
    .replace(/\n\n/g, "</p><p>");

  // Wrap in paragraph if not already
  if (!html.startsWith("<")) {
    html = `<p>${html}</p>`;
  }
  // Wrap consecutive <li> items in <ul>
  html = html.replace(/(<li[^>]*>.*?<\/li>)\s*(?=<li)/g, "$1");
  if (html.includes("<li")) {
    html = html.replace(
      /((?:<li[^>]*>.*?<\/li>\s*)+)/g,
      '<ul class="space-y-0.5 my-1">$1</ul>'
    );
  }

  return html;
}

function formatTimestamp(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  const isToday = d.toDateString() === now.toDateString();
  const time = d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
  if (isToday) return time;
  return `${d.getMonth() + 1}/${d.getDate()} ${time}`;
}

export function ChatMessage({ message, onClickPaper }: ChatMessageProps) {
  const navigate = useNavigate();
  const isUser = message.role === "user";
  const isAssistant = message.role === "assistant";

  const hasToolCall =
    isAssistant && message.toolCall && !message.toolResult && message.content === "";
  const hasToolResult =
    isAssistant && message.toolResult?.result?.papers && message.toolResult.result.papers.length > 0;
  const hasToolResultSummary =
    isAssistant && message.toolResult?.result?.summary;
  const showContent = isAssistant && message.content;

  const handlePaperClick = (arxivId: string) => {
    if (onClickPaper) {
      onClickPaper(arxivId);
    } else {
      navigate(`/paper/${arxivId}`);
    }
  };

  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}>
      {/* Message bubble */}
      {isUser && (
        <div className="bg-accent/10 text-primary rounded-lg rounded-tr-sm max-w-[85%] ml-auto px-3 py-2 font-body text-[13px]">
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
        </div>
      )}

      {isAssistant && (
        <div className="bg-page border border-border rounded-lg rounded-tl-sm max-w-[85%]">
          {/* Tool call indicator */}
          {hasToolCall && (
            <div className="bg-accent-soft/10 border border-accent-soft/30 rounded px-2 py-1 text-[12px] text-accent-soft">
              {message.toolCall!.tool === "search_papers"
                ? "正在搜索论文..."
                : message.toolCall!.tool === "analyze_papers"
                  ? "正在分析论文..."
                  : `执行中: ${message.toolCall!.tool}`}
            </div>
          )}

          {/* Content */}
          {showContent && (
            <div
              className="px-3 py-2 text-[13px] font-body text-primary leading-relaxed"
              dangerouslySetInnerHTML={{ __html: formatContent(message.content) }}
            />
          )}

          {/* Tool result papers */}
          {hasToolResult && (
            <div className="px-3 py-2 space-y-2">
              {message.toolResult!.result.papers!.map((paper) => {
                const authors =
                  paper.authors && paper.authors.length > 0
                    ? paper.authors
                        .slice(0, 3)
                        .map((a) =>
                          typeof a === "string" ? a : a.name?.split(" ").pop() || a.name || ""
                        )
                        .join(", ") + (paper.authors.length > 3 ? " et al." : "")
                    : "";
                return (
                  <div
                    key={paper.arxiv_id}
                    className="border-l-2 border-accent/30 pl-2 hover:border-accent/50 cursor-pointer transition-colors"
                    onClick={() => handlePaperClick(paper.arxiv_id)}
                  >
                    <p className="font-display text-[13px] text-primary line-clamp-1">
                      {paper.title}
                    </p>
                    <p className="text-[11px] text-secondary">
                      {authors}
                      {paper.year && ` · ${paper.year}`}
                    </p>
                  </div>
                );
              })}
            </div>
          )}

          {/* Tool result summary */}
          {hasToolResultSummary && !hasToolResult && (
            <div className="px-3 py-2 text-[13px] text-secondary font-body">
              {message.toolResult!.result.summary}
            </div>
          )}
        </div>
      )}

      {/* Timestamp */}
      <span className="text-[11px] text-tertiary mt-1 px-1">
        {formatTimestamp(message.timestamp)}
      </span>
    </div>
  );
}
