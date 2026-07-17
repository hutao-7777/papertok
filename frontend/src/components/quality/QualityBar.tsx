interface QualityBarProps {
  label: string;
  score: number;
  max?: number;
}

export function QualityBar({ label, score, max = 10 }: QualityBarProps) {
  const pct = Math.min(100, Math.max(0, (score / max) * 100));

  return (
    <div className="flex items-center gap-3">
      <span className="w-16 font-display text-[13px] text-secondary flex-shrink-0">{label}</span>
      <div className="flex-1 h-1.5 bg-input rounded-full overflow-hidden">
        <div
          className="h-full bg-accent rounded-full transition-all duration-700 ease-out"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="font-mono text-[12px] text-primary w-6 text-right">{score}</span>
    </div>
  );
}
