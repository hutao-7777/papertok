import { useEffect, useState, useCallback } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import { SearchBar } from "../components/search/SearchBar";

import { PaperCard } from "../components/paper/PaperCard";
import { PaperSkeleton } from "../components/paper/PaperSkeleton";
import { EmptyState } from "../components/shared/EmptyState";
import { useSearch } from "../hooks/useSearch";
import { AIChatPanel } from "../components/chat";
import { api } from "../lib/api";
import type { PaperWithQuality } from "../lib/types";

export function SearchResults() {
  const [searchParams] = useSearchParams();
  const query = searchParams.get("q") || "";
  const { results, isSearching, logMessages, error, search } = useSearch();
  const navigate = useNavigate();

  const aiMode = searchParams.get("ai") === "1";

  const [allPapers, setAllPapers] = useState<PaperWithQuality[]>([]);
  const [currentPage, setCurrentPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);

  // Selection mode for AI chat
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // Title translation
  const [titleTranslations, setTitleTranslations] = useState<Record<string, string>>({});
  const [isTranslating, setIsTranslating] = useState(false);
  const [showTranslated, setShowTranslated] = useState(false);

  useEffect(() => {
    if (query) search(query, aiMode);
  }, [query, aiMode]);

  useEffect(() => {
    if (results && results.ranked) {
      setAllPapers(results.ranked);
      setCurrentPage(1);
      setHasMore(results.ranked.length >= 50);
    }
  }, [results]);

  const handleLoadMore = async () => {
    if (isLoadingMore || !hasMore) return;
    setIsLoadingMore(true);
    const nextPage = currentPage + 1;
    try {
      const more = await api.searchMore(query, nextPage);
      setAllPapers(prev => [...prev, ...more.ranked]);
      setCurrentPage(nextPage);
      setHasMore(more.has_more);
    } catch (e) {
      console.error("Failed to load more papers:", e);
    } finally {
      setIsLoadingMore(false);
    }
  };

  const toggleSelect = useCallback((arxivId: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      if (next.has(arxivId)) next.delete(arxivId);
      else next.add(arxivId);
      return next;
    });
  }, []);

  const selectAll = useCallback(() => {
    setSelectedIds(new Set(allPapers.map(p => p.arxiv_id)));
  }, [allPapers]);

  const clearSelection = useCallback(() => {
    setSelectedIds(new Set());
    setSelectMode(false);
  }, []);

  const handleTranslateTitles = async () => {
    if (showTranslated) {
      // Toggle back to original
      setShowTranslated(false);
      return;
    }

    // If already have translations cached, just toggle
    if (Object.keys(titleTranslations).length > 0) {
      setShowTranslated(true);
      return;
    }

    setIsTranslating(true);
    try {
      const titles = allPapers.map(p => ({ arxiv_id: p.arxiv_id, title: p.title }));
      const data = await api.translateTitles(titles);
      setTitleTranslations(data.translations || {});
      setShowTranslated(true);
    } catch (e) {
      console.error("Translation failed:", e);
    } finally {
      setIsTranslating(false);
    }
  };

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
        </div>
      </header>

      <div className="max-w-[1200px] mx-auto px-4 md:px-8 py-4">
        <div className="flex gap-0">
          {/* Left: Results */}
          <div className="flex-1 min-w-0 max-w-[760px]">
            {error && (
              <div className="mb-4 p-3 bg-accent/5 border border-accent/30">
                <p className="text-[13px] text-accent font-body">{error}</p>
              </div>
            )}

            {isSearching && aiMode && (
              <div className="mb-4 p-3 bg-card border border-border">
                <p className="text-[13px] font-body text-text-secondary">
                  {logMessages.map(e => String(e.data?.message || "")).filter(Boolean).join(" / ") || "AI 正在帮你找..."}
                </p>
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
                {/* Select + Result count bar */}
                <div className="mb-4 flex items-center gap-3">
                  {!selectMode ? (
                    <button
                      onClick={() => setSelectMode(true)}
                      className="px-3 py-1.5 border border-accent/50 text-accent font-body text-[12px]
                                 hover:bg-accent hover:text-white transition-colors duration-200 flex-shrink-0"
                    >
                      选择论文
                    </button>
                  ) : (
                    <div className="flex items-center gap-2 flex-shrink-0">
                      <button
                        onClick={selectAll}
                        className="px-3 py-1.5 text-[12px] text-text-secondary font-body
                                   hover:text-accent transition-colors border border-transparent hover:border-accent/30"
                      >
                        全选
                      </button>
                      <button
                        onClick={() => setSelectedIds(new Set())}
                        className="px-3 py-1.5 text-[12px] text-text-secondary font-body
                                   hover:text-accent transition-colors border border-transparent hover:border-accent/30"
                      >
                        取消选择
                      </button>
                      <span className="text-[12px] text-tertiary">
                        已选 {selectedIds.size} 篇
                      </span>
                      <button
                        onClick={clearSelection}
                        className="px-3 py-1.5 text-[12px] text-accent font-body
                                   hover:text-accent/80 transition-colors"
                      >
                        退出
                      </button>
                    </div>
                  )}
                  <div className="flex-1 p-3 bg-card border border-border flex items-center justify-between">
                    <p className="text-[13px] font-body text-text-secondary">
                      共 {allPapers.length} 篇结果{results.total > allPapers.length ? ` (共 ${results.total} 篇)` : ""}
                      {selectMode && selectedIds.size > 0 && (
                        <span className="ml-2 text-accent">· 在墨谈中讨论已选论文</span>
                      )}
                    </p>
                    <button
                      onClick={handleTranslateTitles}
                      disabled={isTranslating}
                      className="px-3 py-1 text-[12px] font-body border border-accent/30 text-accent
                                 hover:bg-accent hover:text-white transition-colors duration-200
                                 disabled:opacity-50 disabled:cursor-not-allowed flex-shrink-0"
                    >
                      {isTranslating ? (
                        <span className="inline-flex items-center gap-1">
                          <span className="w-2.5 h-2.5 border border-accent border-t-transparent rounded-full animate-spin" />
                          翻译中...
                        </span>
                      ) : showTranslated ? "展示原文" : "AI 翻译标题"}
                    </button>
                  </div>
                </div>
                {allPapers.map((paper, i) => (
                  <PaperCard
                    key={paper.arxiv_id || i}
                    paper={paper}
                    onClick={selectMode ? undefined : () => navigate(`/paper/${paper.arxiv_id}`)}
                    selectable={selectMode}
                    checked={selectedIds.has(paper.arxiv_id)}
                    onToggleSelect={() => toggleSelect(paper.arxiv_id)}
                    translatedTitle={showTranslated ? titleTranslations[paper.arxiv_id] : undefined}
                  />
                ))}
                {hasMore && (
                  <div className="mt-6 mb-8 flex justify-center">
                    <button
                      onClick={handleLoadMore}
                      disabled={isLoadingMore}
                      className="px-6 py-2.5 border-2 border-accent/40 text-accent font-body text-[14px]
                                 hover:border-accent hover:bg-accent hover:text-white
                                 active:scale-[0.98] transition-all duration-300
                                 disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {isLoadingMore ? (
                        <span className="inline-flex items-center gap-2">
                          <span className="w-3 h-3 border border-accent border-t-transparent rounded-full animate-spin" />
                          加载中...
                        </span>
                      ) : (
                        "寻找更多论文"
                      )}
                    </button>
                  </div>
                )}
              </>
            )}

            {results && (!results.ranked || results.ranked.length === 0) && (
              <EmptyState message="没有找到匹配的论文，试试用更宽泛的关键词" />
            )}
          </div>

          {/* Right: Chat Panel (desktop only) */}
          {results && results.ranked && results.ranked.length > 0 && (
            <div className="hidden lg:block w-[400px] flex-shrink-0">
              <div className="sticky top-12 h-[calc(100vh-3rem)]">
                <AIChatPanel
                  arxivIds={allPapers.map(p => p.arxiv_id)}
                  selectedIds={selectMode ? Array.from(selectedIds) : undefined}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* AIChatPanel handles its own mobile FAB via its internal state */}
    </div>
  );
}
