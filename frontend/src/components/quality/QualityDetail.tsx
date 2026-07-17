import { QualityBar } from "./QualityBar";

interface QualityDetailProps {
  quality_score: number;
  reasoning?: string;
  novelty?: number;
  rigor?: number;
  impact?: number;
}

export function QualityDetail({ quality_score, reasoning, novelty, rigor, impact }: QualityDetailProps) {
  return (
    <div className="mt-8 p-6 bg-card border border-border relative">
      {/* Left red line — colophon style */}
      <div className="absolute left-0 top-4 bottom-4 w-[2px] bg-accent/30" />

      <div className="pl-6">
        {/* Big score + label */}
        <div className="flex items-center gap-4 mb-5">
          <div className="w-14 h-14 rounded-full bg-accent text-white
                          flex items-center justify-center
                          font-display text-[22px] font-bold shadow-sm">
            {quality_score}
          </div>
          <span className="font-display text-[16px] text-secondary">含金量评分</span>
        </div>

        {/* Dimension bars */}
        <div className="space-y-3 mb-4 max-w-md">
          <QualityBar label="创新性" score={novelty ?? 0} />
          <QualityBar label="严谨度" score={rigor ?? 0} />
          <QualityBar label="影响力" score={impact ?? 0} />
        </div>

        {/* AI analysis — colophon style */}
        {reasoning && (
          <blockquote className="pt-4 border-t border-border">
            <p className="font-display text-[14px] text-secondary leading-relaxed">
              {reasoning}
            </p>
          </blockquote>
        )}
      </div>
    </div>
  );
}
