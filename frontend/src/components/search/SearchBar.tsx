import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

export function SearchBar() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const navigate = useNavigate();

  const handleSearch = () => {
    if (query.trim()) {
      navigate(`/search?q=${encodeURIComponent(query.trim())}`);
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
        className="px-3 py-1 bg-accent text-white font-body text-[12px] hover:bg-accent/90
                   active:scale-[0.98] transition-all">
        搜索
      </button>
    </div>
  );
}
