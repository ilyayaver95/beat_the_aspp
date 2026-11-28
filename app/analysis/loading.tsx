import { PageSkeleton, Skeleton } from "@/components/Skeleton";

export default function Loading() {
  return (
    <PageSkeleton>
      {/* Run bar */}
      <div className="mb-4 rounded-card border border-line bg-surface p-4">
        <div className="flex gap-2">
          <Skeleton className="h-12 flex-1" />
          <Skeleton className="h-12 w-24" />
        </div>
      </div>
      {/* Watchlist grid */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {Array.from({ length: 8 }).map((_, i) => (
          <div key={i} className="rounded-card border border-line bg-surface p-4">
            <Skeleton className="mb-2 h-4 w-14" />
            <Skeleton className="mb-3 h-3 w-24" />
            <Skeleton className="h-5 w-20" />
          </div>
        ))}
      </div>
    </PageSkeleton>
  );
}
