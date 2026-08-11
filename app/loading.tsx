import { CardSkeleton, PageSkeleton, Skeleton } from "@/components/Skeleton";

export default function Loading() {
  return (
    <PageSkeleton>
      <Skeleton className="mb-6 h-7 w-44" />
      <div className="grid gap-3 sm:grid-cols-2">
        <CardSkeleton lines={4} />
        <CardSkeleton lines={4} />
      </div>
      <div className="mt-3">
        <CardSkeleton lines={1} />
      </div>
    </PageSkeleton>
  );
}
