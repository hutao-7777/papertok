import { useRecommend } from "../../hooks/useRecommend";
import { PaperCard } from "../paper/PaperCard";
import { PaperSkeleton } from "../paper/PaperSkeleton";
import { EmptyState } from "../shared/EmptyState";
import { useNavigate } from "react-router-dom";

export function RecommendFeed() {
  const { recommendations, loading, refresh } = useRecommend(20);
  const navigate = useNavigate();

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
          onClick: () => {
            const el = document.querySelector<HTMLInputElement>("input[placeholder*=\"搜索\"]");
            el?.focus();
          },
        }}
      />
    );
  }

  return (
    <div>
      {recommendations.map((rec, i) => (
        <div key={rec.paper.arxiv_id || i}>
          <div className="flex items-center gap-2 mt-0">
            <span className="text-[11px] text-text-tertiary font-body">{rec.reason}</span>
          </div>
          <PaperCard
            paper={rec.paper}
            onClick={() => navigate(`/paper/${rec.paper.arxiv_id}`)}
          />
        </div>
      ))}
      <div className="text-center mt-6">
        <button
          onClick={refresh}
          className="px-4 py-1.5 text-[12px] text-text-secondary hover:text-accent font-body transition-colors"
        >
          刷新推荐
        </button>
      </div>
    </div>
  );
}
