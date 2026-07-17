import { useEffect } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import { SearchBar } from "../components/search/SearchBar";
import { SearchOptions } from "../components/search/SearchOptions";
import { PaperCard } from "../components/paper/PaperCard";
import { PaperSkeleton } from "../components/paper/PaperSkeleton";
import { EmptyState } from "../components/shared/EmptyState";
import { useSearch } from "../hooks/useSearch";

export function SearchResults() {
  const [searchParams] = useSearchParams();
  const query = searchParams.get("q") || "";
  const { results, isSearching, logMessages, error, search } = useSearch();
  const navigate = useNavigate();

  useEffect(() => {
    if (query) search(query);
  }, [query]);

  const logText = logMessages
    .map((e) => String(e.data?.message || ""))
    .filter(Boolean)
    .join(" / ");

  const rankingActive = logMessages.some(
    (e) => e.type === "stage" && e.data?.stage === "ranking" && e.data?.status === "processing"
  );

  return (
    <div className="min-h-screen bg-page">
      {/* Bamboo decoration - right edge */}
      <div className="fixed right-0 top-12 bottom-0 w-12 opacity-10 pointer-events-none z-0 hidden md:block">
        <img src="/images/bamboo-silhouette.svg" alt=""
             className="w-full h-full object-cover" />
      </div>
      <header className="sticky top-0 z-40 bg-page/95 backdrop-blur-sm border-b border-border">
        <div className="max-w-[1200px] mx-auto flex items-center gap-4 px-4 md:px-8 h-12">
          <button
            onClick={() => navigate("/")}
            className="text-text-secondary hover:text-accent transition-colors text-[13px] font-body flex-shrink-0"
          >
            ← 返回
          </button>
          <SearchBar />
          <SearchOptions />
        </div>
      </header>

      <div className="max-w-[1200px] mx-auto px-4 md:px-8 py-4">
        <div className="max-w-[860px]">
          {isSearching && (
            <div className="mb-4 p-3 bg-card border border-border">
              <p className="text-[13px] font-body text-text-secondary">
                {logText || "搜索中..."}
                {rankingActive && " (AI 正在分析含金量)"}
              </p>
            </div>
          )}

          {error && (
            <div className="mb-4 p-3 bg-accent/5 border border-accent/30">
              <p className="text-[13px] text-accent font-body">{error}</p>
            </div>
          )}

          {isSearching && !results && (
            <div className="space-y-0">
              {Array.from({ length: 5 }).map((_, i) => (
                <PaperSkeleton key={i} />
              ))}
            </div>
          )}

          {results && results.ranked && results.ranked.length > 0 && (
            <>
              <div className="mb-4 p-3 bg-card border border-border">
                <p className="text-[13px] font-body text-text-secondary">
                  共 {results.total} 篇结果 · 含金量评分已完成
                </p>
              </div>
              {results.ranked.map((paper, i) => (
                <PaperCard
                  key={paper.arxiv_id || i}
                  paper={paper}
                  onClick={() => navigate(`/paper/${paper.arxiv_id}`)}
                />
              ))}
            </>
          )}

          {results && (!results.ranked || results.ranked.length === 0) && (
            <EmptyState message="没有找到匹配的论文，试试用更宽泛的关键词" />
          )}
        </div>
      </div>
    </div>
  );
}
