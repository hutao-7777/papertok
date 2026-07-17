interface SearchOptionsProps {
  sortBy?: string;
  onSortChange?: (sort: string) => void;
}

export function SearchOptions({ sortBy = "quality", onSortChange }: SearchOptionsProps) {
  const options = [
    { value: "quality", label: "◎ 含金量" },
    { value: "recent", label: "↑ 最新" },
    { value: "cited", label: "↓ 引用" },
  ];

  return (
    <div className="flex gap-1">
      {options.map(o => (
        <button key={o.value}
          onClick={() => onSortChange?.(o.value)}
          className={`px-3 py-1 text-[12px] font-body rounded transition-colors
            ${sortBy === o.value ? "bg-accent text-white" : "text-text-secondary hover:text-accent"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
