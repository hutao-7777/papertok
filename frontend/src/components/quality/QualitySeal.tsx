interface QualitySealProps {
  score: number;
  size?: "sm" | "md";
}

export function QualitySeal({ score, size = "md" }: QualitySealProps) {
  const colorClass = score >= 7
    ? "bg-accent text-white"
    : score >= 4
      ? "bg-accent-soft text-white"
      : "bg-quality-low text-white";

  const sizeClass = size === "sm" ? "w-8 h-8 text-[12px]" : "w-10 h-10 text-[14px]";

  return (
    <div
      className={`inline-flex items-center justify-center rounded-full font-display font-bold
                  shadow-sm select-none flex-shrink-0 ${colorClass} ${sizeClass}
                  group-hover:scale-105 transition-transform`}
      title={`含金量 ${score.toFixed(1)}/10`}
    >
      {score.toFixed(1)}
    </div>
  );
}
