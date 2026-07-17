export function PaperSkeleton() {
  return (
    <div className="py-6 px-1 border-b border-divider animate-pulse">
      <div className="flex justify-between gap-4">
        <div className="flex-1 space-y-2">
          <div className="h-5 bg-border rounded w-3/4" />
          <div className="h-3 bg-border rounded w-1/2" />
          <div className="h-3 bg-border rounded w-full" />
          <div className="h-3 bg-border rounded w-2/3" />
        </div>
        <div className="w-10 h-10 bg-border rounded-full flex-shrink-0" />
      </div>
      <div className="flex gap-3 mt-3">
        <div className="w-12 h-3 bg-border rounded" />
        <div className="w-12 h-3 bg-border rounded" />
        <div className="w-12 h-3 bg-border rounded" />
      </div>
    </div>
  );
}
