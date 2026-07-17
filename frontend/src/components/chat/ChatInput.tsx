import { useRef, useCallback, useEffect, useState } from "react";

interface ChatInputProps {
  onSend: (content: string) => void;
  disabled: boolean;
  isStreaming?: boolean;
  onStop?: () => void;
}

export function ChatInput({ onSend, disabled, isStreaming, onStop }: ChatInputProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [value, setValue] = useState("");

  const autoExpand = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    const lineHeight = 20;
    const minRows = 2;
    const maxRows = 6;
    const minHeight = minRows * lineHeight;
    const maxHeight = maxRows * lineHeight;
    const newHeight = Math.min(Math.max(el.scrollHeight, minHeight), maxHeight);
    el.style.height = `${newHeight}px`;
  }, []);

  useEffect(() => {
    autoExpand();
  }, [value, autoExpand]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!isStreaming) {
        handleSend();
      }
    }
  };

  const handleSend = () => {
    const trimmed = value.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setValue("");
    // Reset textarea height
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  };

  return (
    <div className="flex items-end gap-2">
      <textarea
        ref={textareaRef}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={handleKeyDown}
        disabled={disabled}
        placeholder="向 AI 提问，或让它帮你找论文..."
        rows={2}
        className="bg-input border-0 border-b border-border focus:border-accent focus:outline-none
                   text-[13px] font-body text-primary placeholder:text-tertiary
                   w-full resize-none min-h-[40px] max-h-[120px] py-1.5 px-1
                   disabled:opacity-50 disabled:cursor-not-allowed"
      />
      <button
        onClick={handleSend}
        disabled={disabled || !value.trim()}
        className="bg-accent text-white font-body text-[12px] px-3 py-1.5
                   hover:bg-accent/90 active:scale-[0.98] transition-all
                   disabled:opacity-40 disabled:cursor-not-allowed flex-shrink-0"
      >
        发送
      </button>
      {isStreaming && (
        <button
          onClick={onStop}
          className="border border-accent text-accent font-body text-[12px] px-3 py-1.5
                     hover:bg-accent/10 active:scale-[0.98] transition-all flex-shrink-0"
        >
          中断
        </button>
      )}
    </div>
  );
}
