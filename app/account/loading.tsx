import { CardSkeleton, PageSkeleton, Skeleton } from "@/components/Skeleton";

export default function Loading() {
  return (
    <PageSkeleton>
      <Skeleton className="mb-6 h-6 w-32" />
      <div className="space-y-3">
        <CardSkeleton lines={2} />
        <CardSkeleton lines={4} />
        <CardSkeleton lines={3} />
      </div>
    </PageSkeleton>
  );
}
