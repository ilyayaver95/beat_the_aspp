import { CardSkeleton, PageSkeleton, Skeleton } from "@/components/Skeleton";

export default function Loading() {
  return (
    <PageSkeleton>
      {/* Hero figure */}
      <div className="mb-4 rounded-card border border-line bg-surface p-6">
        <Skeleton className="mb-3 h-3 w-28" />
        <Skeleton className="h-9 w-52" />
      </div>
      {/* Stat tiles */}
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="rounded-card border border-line bg-surface p-4">
            <Skeleton className="mb-2 h-3 w-16" />
            <Skeleton className="h-5 w-24" />
          </div>
        ))}
      </div>
      {/* Positions table */}
      <CardSkeleton lines={8} />
    </PageSkeleton>
  );
}
