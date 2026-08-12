"use client";

/**
 * components/CostPanel.tsx
 * ========================
 * Token and spend totals. Ports the cost panel at app.py:498.
 *
 * Only Anthropic calls are metered: cost_tracker wraps the Anthropic
 * client's messages interface and nothing else, which is also true in
 * the local app. Groq runs are free and simply do not appear — said
 * plainly here, because a panel reading $0.00 after a dozen runs would
 * otherwise look broken.
 */
import { useEffect, useState } from "react";

type Bucket = {
  input: number;
  output: number;
  cache_write: number;
  cache_read: number;
  cost: number;
  calls: number;
};
export type Costs = {
  day: Bucket;
  month: Bucket;
  total: Bucket;
  by_model: { model: string; calls: number; cost: number }[];
};

const usd = (n: number) => `$${n.toFixed(n < 1 ? 4 : 2)}`;
const tok = (n: number) =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}M`
    : n >= 1_000
      ? `${(n / 1_000).toFixed(1)}k`
      : String(n);

function Col({ label, b }: { label: string; b: Bucket }) {
  return (
    <div className="rounded-ctl border border-line bg-app p-3">
      <p className="text-micro tracking-wide text-faint uppercase">{label}</p>
      <p className="tnum mt-1 text-title font-semibold text-ink">
        {usd(b.cost)}
      </p>
      <p className="tnum mt-1 text-caption text-faint">
        {b.calls} calls · {tok(b.input)} in · {tok(b.output)} out
      </p>
    </div>
  );
}

export function CostPanel({
  initial,
  canSeeAll = false,
}: {
  initial: Costs | null;
  // Deployment-wide spend is the bill-payer's view; everyone else gets
  // only their own numbers (the API enforces this too — hiding the
  // toggle is UX, not security).
  canSeeAll?: boolean;
}) {
  const [scope, setScope] = useState<"me" | "all">("me");
  const [costs, setCosts] = useState<Costs | null>(initial);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    fetch(`/api/costs?scope=${scope}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!cancelled && d) setCosts(d);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [scope, open]);

  return (
    <section className="overflow-hidden rounded-card border border-line bg-surface">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-[52px] w-full items-center justify-between gap-3 px-4 text-left transition-colors hover:bg-wash"
      >
        <span className="text-caption font-semibold tracking-wide text-muted uppercase">
          API cost
        </span>
        <span className="flex items-center gap-2">
          <span className="tnum text-body font-semibold text-ink">
            {costs ? usd(costs.total.cost) : "—"}
          </span>
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            className={`h-4 w-4 text-faint transition-transform ${open ? "rotate-180" : ""}`}
            aria-hidden="true"
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        </span>
      </button>

      {open && (
        <div className="border-t border-line p-4">
          <div className="mb-3 flex gap-1 rounded-ctl bg-app p-1">
            {(
              (canSeeAll
                ? ([
                    ["me", "Mine"],
                    ["all", "Everyone"],
                  ] as const)
                : ([["me", "Mine"]] as const))
            ).map(([v, label]) => (
              <button
                key={v}
                type="button"
                onClick={() => setScope(v)}
                className={`min-h-[34px] flex-1 rounded-ctl px-3 text-caption transition-colors ${
                  scope === v
                    ? "bg-raised font-medium text-ink"
                    : "text-faint hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {costs && (
            <>
              <div className="grid grid-cols-3 gap-2">
                <Col label="24 hours" b={costs.day} />
                <Col label="30 days" b={costs.month} />
                <Col label="All time" b={costs.total} />
              </div>

              {costs.by_model.length > 0 && (
                <ul className="mt-3 space-y-1">
                  {costs.by_model.map((m) => (
                    <li
                      key={m.model}
                      className="flex items-center justify-between gap-2 text-caption"
                    >
                      <span className="truncate text-muted">{m.model}</span>
                      <span className="tnum shrink-0 text-ink">
                        {m.calls} · {usd(m.cost)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}

          <p className="mt-3 text-caption leading-relaxed text-faint">
            Anthropic calls only. Groq runs on its free tier and is not
            metered, so a Groq-only history shows $0.00.
          </p>
        </div>
      )}
    </section>
  );
}
