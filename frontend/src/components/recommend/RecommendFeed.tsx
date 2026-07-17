import { useState, useCallback, useEffect } from "react";
import { useRecommend } from "../../hooks/useRecommend";
import { PaperCard } from "../paper/PaperCard";
import { PaperSkeleton } from "../paper/PaperSkeleton";
import { EmptyState } from "../shared/EmptyState";
import { useToast } from "../shared/Toast";
import { api } from "../../lib/api";
import type { Recommendation } from "../../lib/types";
import { useNavigate } from "react-router-dom";

export function RecommendFeed() {
  const { recommendations: initialRecs, loading, refresh } = useRecommend(20);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [translations, setTranslations] = useState<Record<string, string>>({});
  const [removingIds, setRemovingIds] = useState<Set<string>>(new Set());
  const navigate = useNavigate();
  const { showToast } = useToast();

  // Sync initial recommendations + auto-translate
  const [initialized, setInitialized] = useState(false);
  useEffect(() => {
    if (!initialized && initialRecs.length > 0) {
      setRecommendations(initialRecs);
      setInitialized(true);

      // Auto-translate all titles in one batch
      (async () => {
        try {
          const titles = initialRecs.map(r => ({
            arxiv_id: r.paper.arxiv_id,
            title: r.paper.title,
          }));
          const res = await api.translateTitles(titles);
          if (res.translations) setTranslations(res.translations);
        } catch {
          // translations silently fail — show original titles
        }
      })();
    }
  }, [initialized, initialRecs]);

  const handleDislike = useCallback(async (rec: Recommendation, e: React.MouseEvent) => {
    e.stopPropagation();
    const arxivId = rec.paper.arxiv_id;

    setRemovingIds(prev => new Set(prev).add(arxivId));

    try {
      await api.recordPreference(arxivId, "dislike", -1);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "记录失败", "error");
    }

    setTimeout(async () => {
      setRecommendations(prev => prev.filter(r => r.paper.arxiv_id !== arxivId));
      setRemovingIds(prev => {
        const next = new Set(prev);
        next.delete(arxivId);
        return next;
      });

      try {
        const newRecs = await api.getRecommendations(1);
        if (newRecs && newRecs.length > 0) {
          setRecommendations(prev => [...prev, newRecs[0]]);

          // Translate the new paper
          try {
            const titles = [{ arxiv_id: newRecs[0].paper.arxiv_id, title: newRecs[0].paper.title }];
            const tres = await api.translateTitles(titles);
            if (tres.translations) {
              setTranslations(prev => ({ ...prev, ...tres.translations }));
            }
          } catch { /* ignore */ }
        }
      } catch { /* ignore */ }
    }, 300);
  }, [showToast]);

  if (loading) {
    return (
      <div className="space-y-0">
        {Array.from({ length: 5 }).map((_, i) => (
          <PaperSkeleton key={i} />
        ))}
      </div>
    );
  }

  if (!recommendations || recommendations.length === 0) {
    return (
      <EmptyState
        message="还没有推荐数据，搜索并收藏几篇论文后，系统会学习你的偏好"
        action={{
          label: "开始搜索",
          onClick: () => navigate("/"),
        }}
      />
    );
  }

  return (
    <div>
      {recommendations.map((rec, i) => (
        <div
          key={rec.paper.arxiv_id || i}
          className={`transition-all duration-300 ${
            removingIds.has(rec.paper.arxiv_id)
              ? "opacity-0 max-h-0 overflow-hidden translate-x-8"
              : "opacity-100"
          }`}
        >
          <div className="flex items-center gap-2 mt-0">
            <span className="text-[11px] text-text-tertiary font-body">{rec.reason}</span>
            <button
              onClick={(e) => handleDislike(rec, e)}
              className="text-[11px] text-tertiary hover:text-accent transition-colors font-body ml-auto"
              title="不喜欢，换一篇"
            >
              不喜欢
            </button>
          </div>
          <PaperCard
            paper={rec.paper}
            onClick={() => navigate(`/paper/${rec.paper.arxiv_id}`)}
            translatedTitle={translations[rec.paper.arxiv_id]}
          />
        </div>
      ))}
      <div className="text-center mt-6">
        <button
          onClick={() => {
            setRecommendations([]);
            setTranslations({});
            setInitialized(false);
            refresh();
          }}
          className="px-4 py-1.5 text-[12px] text-text-secondary hover:text-accent font-body transition-colors"
        >
          刷新推荐
        </button>
      </div>
    </div>
  );
}
