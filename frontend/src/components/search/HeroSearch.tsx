import { useState } from "react";
import { useNavigate } from "react-router-dom";

export function HeroSearch() {
  const [query, setQuery] = useState("");
  const navigate = useNavigate();

  const handleSearch = () => {
    if (query.trim()) {
      navigate(`/search?q=${encodeURIComponent(query.trim())}`);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") handleSearch();
  };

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
        {/* Vertical title */}
        <h1 className="font-display text-[42px] leading-normal text-primary
                       [writing-mode:vertical-rl] mx-auto mb-10
                       max-md:text-[28px] max-md:[writing-mode:horizontal-tb]"
            style={{ textOrientation: "upright" }}>
          论文检索
        </h1>

        {/* Search box */}
        <div className="relative w-[560px] max-w-[85vw]">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            className="w-full h-12 px-5 text-[18px] bg-input/70 backdrop-blur-sm
                       border-0 border-b-2 border-border
                       focus:border-accent focus:bg-card focus:outline-none
                       transition-all duration-300
                       font-body text-primary placeholder:text-tertiary"
            placeholder="搜索论文、研究方向..."
          />
        </div>

        {/* Options */}
        <div className="flex items-center gap-3 mt-5 justify-center">
          <span className="text-[13px] text-text-secondary font-body">arXiv</span>
          <span className="text-[13px] text-text-secondary font-body">含金量排序</span>
          <button
            onClick={handleSearch}
            className="px-6 py-2 bg-accent text-white font-body text-[14px] tracking-wider
                       hover:bg-accent/90 active:scale-[0.98] transition-all duration-200"
          >
            搜索
          </button>
        </div>
      </div>
    </section>
  );
}
