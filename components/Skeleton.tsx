/**
 * components/Skeleton.tsx
 * =======================
 * Placeholder blocks for route loading states.
 *
 * Every page here is force-dynamic and waits on the Python API, so
 * without a loading.tsx a navigation paints NOTHING until the slowest
 * fetch lands — the whole "switching pages is slow" experience. These
 * paint in the first frame while the real page streams in behind them.
 *
 * Shapes echo the page they stand in for; pulse comes from
 * animate-pulse, which the global reduced-motion rule already stills.
 */
export function Skeleton({ className = "" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded-ctl bg-raised ${className}`}
    />
  );
}

export function CardSkeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="rounded-card border border-line bg-surface p-5">
      <Skeleton className="mb-3 h-4 w-24" />
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} className={`mb-2 h-3 ${i % 2 ? "w-3/5" : "w-4/5"}`} />
      ))}
    </div>
  );
}

/** Shared shell: centred column matching AppShell's content width. */
export function PageSkeleton({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-app">
      <div className="mx-auto max-w-6xl px-4 pt-16 sm:px-6" role="status" aria-label="Loading">
        {children}
        <span className="sr-only">Loading…</span>
      </div>
    </div>
  );
}
