import type { PaperWithQuality } from "../../lib/types";
import { PaperCard } from "./PaperCard";
import { PaperSkeleton } from "./PaperSkeleton";
import { EmptyState } from "../shared/EmptyState";

interface PaperListProps {
  papers: PaperWithQuality[];
  loading?: boolean;
  onPaperClick?: (paper: PaperWithQuality) => void;
}

export function PaperList({ papers, loading, onPaperClick }: PaperListProps) {
  if (loading) {
    return (
      <div className="space-y-0">
        {Array.from({ length: 5 }).map((_, i) => (
          <PaperSkeleton key={i} />
        ))}
      </div>
    );
  }

  if (!papers || papers.length === 0) {
    return <EmptyState message="没有找到论文" />;
  }

  return (
    <div>
      {papers.map((paper, i) => (
        <PaperCard
          key={paper.arxiv_id || i}
          paper={paper}
          onClick={() => onPaperClick?.(paper)}
        />
      ))}
    </div>
  );
}
