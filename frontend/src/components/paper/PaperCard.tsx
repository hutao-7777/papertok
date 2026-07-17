import type { PaperWithQuality } from "../../lib/types";
import { QualitySeal } from "../quality/QualitySeal";

interface PaperCardProps {
  paper: PaperWithQuality;
  onClick?: () => void;
  showActions?: boolean;
}

function formatAuthors(authors: PaperWithQuality["authors"]): string {
  if (!authors || authors.length === 0) return "Unknown";
  const names = authors.slice(0, 3).map(a => {
    if (typeof a === "string") return a;
    const name = a.name || "";
    // Extract last name
    const parts = name.split(" ");
    return parts.length > 1 ? parts[parts.length - 1] : name;
  });
  return names.join(", ") + (authors.length > 3 ? " et al." : "");
}

export function PaperCard({ paper, onClick, showActions = true }: PaperCardProps) {
  return (
    <div
      className="group relative py-6 px-1 border-b border-divider
                 hover:bg-card/50 cursor-pointer transition-colors duration-300"
      onClick={onClick}
    >
      {/* Title + quality seal */}
      <div className="flex justify-between items-start gap-4">
        <h3 className="font-display text-[18px] font-semibold leading-snug
                       text-primary group-hover:text-accent transition-colors">
          {paper.title}
        </h3>
        {paper.quality_score != null && (
          <QualitySeal score={paper.quality_score} />
        )}
      </div>

      {/* Metadata */}
      <p className="mt-1.5 text-[13px] text-secondary font-body">
        {formatAuthors(paper.authors)}
        {paper.year && ` · ${paper.year}`}
        {paper.primary_category && ` · ${paper.primary_category}`}
      </p>

      {/* Abstract — max 2 lines */}
      {paper.abstract && (
        <p className="mt-2 text-[14px] text-primary/75 font-body line-clamp-2 leading-relaxed">
          {paper.abstract}
        </p>
      )}

      {/* AI quality reasoning */}
      {paper.quality_reasoning && (
        <div className="mt-2 pl-3 border-l-2 border-accent/30">
          <p className="text-[13px] text-secondary font-display">
            {paper.quality_reasoning}
          </p>
        </div>
      )}

      {/* Action buttons */}
      {showActions && (
        <div className="flex gap-4 mt-2.5 text-[13px] text-secondary font-body">
          <button
            onClick={(e) => { e.stopPropagation(); }}
            className="hover:text-accent transition-colors inline-flex items-center gap-1"
          >
            <span>👍</span> <span>有用</span>
          </button>
          {paper.pdf_url && (
            <a href={paper.pdf_url} target="_blank" rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="hover:text-accent transition-colors inline-flex items-center gap-1"
            >
              <span>📄</span> <span>查看</span>
            </a>
          )}
          <button
            onClick={(e) => { e.stopPropagation(); }}
            className="hover:text-accent transition-colors inline-flex items-center gap-1"
          >
            <span>🔗</span> <span>相似</span>
          </button>
        </div>
      )}
    </div>
  );
}
