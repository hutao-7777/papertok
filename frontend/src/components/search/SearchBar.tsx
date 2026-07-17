import { useState, useCallback, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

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

export function SearchBar() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const navigate = useNavigate();

  useEffect(() => {
    setQuery(searchParams.get("q") || "");
  }, [searchParams]);

  const addToHistory = useCallback((q: string) => {
    const history = loadHistory();
    const next = [q, ...history.filter((x) => x !== q)].slice(0, 10);
    saveHistory(next);
  }, []);

  const handleSearch = () => {
    if (query.trim()) {
      addToHistory(query.trim());
      navigate(`/search?q=${encodeURIComponent(query.trim())}`);
    }
  };

  const handleAISearch = () => {
    if (query.trim()) {
      addToHistory(query.trim());
      navigate(`/search?q=${encodeURIComponent(query.trim())}&ai=1`);
    }
  };

  return (
    <div className="flex items-center gap-2 flex-1 max-w-[480px]">
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") handleSearch(); }}
        className="flex-1 h-9 px-3 text-[14px] bg-input border-0 border-b border-border
                   focus:border-accent focus:outline-none transition-colors font-body text-primary
                   placeholder:text-tertiary"
        placeholder="搜索论文..."
      />
      <button onClick={handleSearch}
        className="px-3 py-1 bg-accent text-white font-body text-[12px] hover:bg-[#A83232]
                   active:scale-[0.98] transition-all">
        搜索
      </button>
      <button onClick={handleAISearch}
        className="px-3 py-1 font-body text-[12px]
                   text-accent/80 hover:text-accent transition-colors duration-300
                   active:scale-[0.98]">
        AI 帮你找
      </button>
    </div>
  );
}
