import type { PaperWithQuality } from "../../lib/types";
import { api } from "../../lib/api";
import { QualitySeal } from "../quality/QualitySeal";
import { useToast } from "../shared/Toast";

interface PaperCardProps {
  paper: PaperWithQuality;
  onClick?: () => void;
  showActions?: boolean;
  selectable?: boolean;
  checked?: boolean;
  onToggleSelect?: () => void;
  translatedTitle?: string;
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

export function PaperCard({ paper, onClick, showActions = true, selectable = false, checked = false, onToggleSelect, translatedTitle }: PaperCardProps) {
  const { showToast } = useToast();

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onClick?.();
    }
  };

  return (
    <div
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      className={`group relative py-6 ${selectable ? 'pl-8' : 'px-1'} border-b border-divider
                 hover:bg-card/50 cursor-pointer transition-colors duration-300`}
      onClick={onClick}
      onKeyDown={handleKeyDown}
    >
      {/* Selection checkbox */}
      {selectable && (
        <div className="absolute left-0 top-6 flex items-center" onClick={(e) => e.stopPropagation()}>
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => {
              e.stopPropagation();
              onToggleSelect?.();
            }}
            className="w-4 h-4 accent-accent cursor-pointer"
          />
        </div>
      )}

      {/* Title + quality seal */}
      <div className="flex justify-between items-start gap-4">
        <div className="flex-1 min-w-0">
          <h3 className="font-display text-[18px] font-semibold leading-snug text-primary group-hover:text-accent transition-colors">
            {translatedTitle || paper.title}
          </h3>
          {translatedTitle && (
            <p className="mt-0.5 text-[13px] text-tertiary font-body line-clamp-2">
              {paper.title}
            </p>
          )}
        </div>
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
            onClick={async (e) => {
              e.stopPropagation();
              try {
                await api.recordPreference(paper.arxiv_id, "like");
                showToast("已记录偏好", "success");
              } catch (err) {
                showToast(err instanceof Error ? err.message : "记录失败", "error");
              }
            }}
            className="hover:text-accent transition-colors inline-flex items-center gap-1"
          >
            <span>👍</span> <span>有用</span>
          </button>
          {paper.pdf_url && paper.pdf_url.startsWith("https://") && (
            <a href={paper.pdf_url} target="_blank" rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()}
              className="hover:text-accent transition-colors inline-flex items-center gap-1"
            >
              <span>📄</span> <span>查看</span>
            </a>
          )}
        </div>
      )}
    </div>
  );
}
