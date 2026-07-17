import { useState, useRef, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";

const STORAGE_KEY = "paperagent_search_history";

function loadHistory(): string[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string").slice(0, 10) : [];
  } catch {
    return [];
  }
}

function saveHistory(history: string[]) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(0, 10)));
  } catch { /* quota exceeded, ignore */ }
}

export function HeroSearch() {
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [history, setHistory] = useState<string[]>(loadHistory);
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement>(null);
  const blurTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const addToHistory = useCallback((q: string) => {
    setHistory((prev) => {
      const next = [q, ...prev.filter((x) => x !== q)].slice(0, 10);
      saveHistory(next);
      return next;
    });
  }, []);

  const removeFromHistory = useCallback((q: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setHistory((prev) => {
      const next = prev.filter((x) => x !== q);
      saveHistory(next);
      return next;
    });
  }, []);

  const handleSearch = useCallback((q?: string) => {
    const term = (q ?? query).trim();
    if (term) {
      addToHistory(term);
      navigate(`/search?q=${encodeURIComponent(term)}`);
    }
  }, [query, addToHistory, navigate]);

  const handleAISearch = useCallback((q?: string) => {
    const term = (q ?? query).trim();
    if (term) {
      addToHistory(term);
      navigate(`/search?q=${encodeURIComponent(term)}&ai=1`);
    }
  }, [query, addToHistory, navigate]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") handleSearch();
  };

  const handleFocus = () => {
    if (blurTimeoutRef.current) {
      clearTimeout(blurTimeoutRef.current);
      blurTimeoutRef.current = null;
    }
    setFocused(true);
  };

  const handleBlur = () => {
    // Small delay so clicks on the dropdown register before it closes
    blurTimeoutRef.current = setTimeout(() => setFocused(false), 150);
  };

  const handleHistoryClick = (item: string) => {
    setQuery(item);
    handleSearch(item);
  };

  // Clean up pending blur timeout on unmount.
  useEffect(() => {
    return () => {
      if (blurTimeoutRef.current) clearTimeout(blurTimeoutRef.current);
    };
  }, []);

  return (
    <section className="relative min-h-[70dvh] flex flex-col items-center justify-center overflow-hidden bg-page">
      {/* Ink wash mountain background */}
      <div className="absolute inset-0 z-0 overflow-hidden">
        <img src="/images/landscape-mountain-water.svg" alt=""
             className="w-full h-full object-cover opacity-60"
             style={{ filter: 'saturate(0.4) brightness(1.05)' }} />
      </div>

      {/* Fade to content below */}
      <div className="absolute bottom-0 inset-x-0 h-24 z-10 bg-gradient-to-t from-page to-transparent" />

      <div className="relative z-20 text-center">
        {/* Calligraphy title — two horizontal lines */}
        <div className="mb-12 mx-auto text-center font-calligraphy text-primary
                        text-[72px] leading-[1.8] tracking-[0.22em]
                        max-md:text-[42px]"
             style={{ textShadow: '2px 2px 0 rgba(196,61,61,0.08)' }}>
          <div>学海无涯</div>
          <div>纸墨为舟</div>
        </div>

        {/* Search box + buttons */}
        <div className="flex flex-col md:flex-row items-stretch md:items-start gap-3 justify-center">
          <div ref={containerRef} className="relative w-[560px] max-w-[85vw]">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              onFocus={handleFocus}
              onBlur={handleBlur}
              className="w-full h-12 px-5 text-[18px] bg-input/70 backdrop-blur-sm
                         border-0 border-b-2 border-border
                         focus:border-accent focus:bg-card focus:outline-none
                         transition-all duration-300
                         font-body text-primary placeholder:text-tertiary"
              placeholder="搜索论文、研究方向..."
            />

            {/* Search history dropdown */}
            {focused && history.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 bg-card border border-border
                              shadow-lg z-30"
                   onMouseDown={(e) => e.preventDefault()}>
                {history.map((item) => (
                  <div
                    key={item}
                    role="button"
                    tabIndex={0}
                    onClick={() => handleHistoryClick(item)}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") handleHistoryClick(item); }}
                    className="flex items-center justify-between px-4 py-2.5
                               cursor-pointer hover:bg-input transition-colors duration-150
                               font-body text-[14px] text-primary outline-none focus:bg-input"
                  >
                    <span className="truncate flex-1 text-left">{item}</span>
                    <button
                      onClick={(e) => removeFromHistory(item, e)}
                      className="flex-shrink-0 ml-3 w-5 h-5 flex items-center justify-center
                                 text-tertiary hover:text-accent transition-colors
                                 text-[11px] leading-none"
                      title="删除此记录"
                    >
                      &#x2715;
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3 justify-center">
            <button
              onClick={() => handleSearch()}
              className="px-6 py-3 bg-accent text-white font-body text-[14px] tracking-[0.08em]
                         hover:bg-[#A83232] active:scale-[0.98] transition-all duration-200
                         shadow-sm shadow-accent/15"
            >
              直接搜索
            </button>
            <button
              onClick={() => handleAISearch()}
              className="px-6 py-3 font-body text-[14px] tracking-[0.08em]
                         text-accent transition-all duration-300
                         hover:text-accent active:scale-[0.98]
                         border border-accent/40 hover:border-accent
                         hover:shadow-[0_0_12px_rgba(196,61,61,0.12)]"
            >
              AI 帮你找
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
