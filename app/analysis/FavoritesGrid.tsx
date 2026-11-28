"use client";

/**
 * app/analysis/FavoritesGrid.tsx
 * ==============================
 * The watchlist. Ports the card grid at app.py:787 plus the add/remove
 * controls that were only in the Streamlit sidebar.
 *
 * Cards show the STORED verdict, not a fresh one. Opening a watchlist
 * must be free; running 23 analyses on page load would spend real money
 * without anyone asking for it. "Scan" refreshes explicitly, one ticker
 * at a time so progress is visible and a failure is per-ticker.
 */
import { useRef, useState, useTransition } from "react";

import { ProgressTape } from "@/components/ProgressTape";

import { QuoteButton } from "@/components/QuoteButton";
import { currency } from "@/lib/format";
import { scoreTone, verdictTone } from "@/lib/analysis-types";

export type GridRow = {
  ticker: string;
  company_name: string | null;
  current_price: number;
  verdict: string | null;
  composite_score: number | null;
  analysis_date: string | null;
  age_days: number | null;
  analysed_price: number | null;
  change_since_pct: number | null;
  support_levels: number[];
};

export function FavoritesGrid({
  initial,
  onPick,
  onScan,
}: {
  initial: GridRow[];
  onPick: (ticker: string) => void;
  /** Runs one ticker with the provider chosen above. Returns an error, or null. */
  onScan: (ticker: string) => Promise<string | null>;
}) {
  const [rows, setRows] = useState(initial);
  const [adding, setAdding] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  // Scan progress: which ticker is running, and how far through.
  const [scanning, setScanning] = useState<{ at: number; of: number } | null>(
    null,
  );
  // The scan's control state. The REF is the source of truth — the loop
  // is one async closure, and React state captured inside it goes stale
  // (the original Stop bug). The state mirror exists only so the buttons
  // re-render. An in-flight ticker cannot be aborted server-side (its
  // cost is already committed), so Pause and Stop take effect at the
  // next ticker boundary — the label says so while they wait.
  type ScanMode = "running" | "pausing" | "paused" | "stopping";
  const modeRef = useRef<ScanMode>("running");
  const [mode, setMode] = useState<ScanMode>("running");
  const setScanMode = (m: ScanMode) => {
    modeRef.current = m;
    setMode(m);
  };
  // Read through a call so TypeScript can't narrow the value across
  // awaits — the buttons mutate it from outside this closure.
  const scanMode = () => modeRef.current;

  async function refresh() {
    const res = await fetch("/api/favorites");
    if (res.ok) setRows(await res.json());
  }

  function add(e: React.FormEvent) {
    e.preventDefault();
    const t = adding.trim().toUpperCase();
    if (!t) return;
    setError(null);
    startTransition(async () => {
      const res = await fetch("/api/favorites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: t }),
      });
      if (!res.ok) {
        setError((await res.json()).error ?? "Could not add that ticker.");
        return;
      }
      setAdding("");
      await refresh();
    });
  }

  function remove(t: string) {
    startTransition(async () => {
      await fetch(`/api/favorites?ticker=${encodeURIComponent(t)}`, {
        method: "DELETE",
      });
      await refresh();
    });
  }

  /**
   * Scan every favourite, one request each.
   *
   * Sequential on purpose: 23 parallel runs would trip a free-tier rate
   * limit and could exhaust the daily quota in one click. The loop also
   * gives a real progress count and an honest stop button.
   *
   * The provider comes from the selector above via onScan, so scanning
   * uses whatever you picked rather than a hardcoded one.
   */
  async function scanAll() {
    setScanMode("running");
    setError(null);
    const list = rows.map((r) => r.ticker);
    for (let i = 0; i < list.length; i++) {
      if (scanMode() === "stopping") break;
      if (scanMode() === "pausing") {
        setScanMode("paused");
        // Sit at the boundary until Continue or Stop. Progress keeps
        // showing where the scan is parked.
        while (scanMode() === "paused") {
          await new Promise((r) => setTimeout(r, 250));
        }
        if (scanMode() === "stopping") break;
      }
      setScanning({ at: i + 1, of: list.length });
      const err = await onScan(list[i]);
      if (err) {
        setError(err);
        // Out of quota is terminal — retrying 22 more times would just
        // repeat the same rejection.
        if (err.toLowerCase().includes("limit")) break;
      }
      await refresh();
    }
    setScanning(null);
    setScanMode("running");
  }

  return (
    <>
      <ProgressTape active={scanning !== null} />
    <section data-tour="watchlist">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
        <h2 className="text-caption font-semibold tracking-wide text-muted uppercase">
          Watchlist <span className="text-faint">{rows.length}</span>
        </h2>
        <div className="flex items-center gap-2">
          {scanning && (
            <span className="text-caption text-muted" role="status">
              {mode === "paused"
                ? `Paused at ${scanning.at} of ${scanning.of}`
                : mode === "pausing"
                  ? `Finishing ${scanning.at} of ${scanning.of}, then pausing…`
                  : mode === "stopping"
                    ? `Finishing ${scanning.at} of ${scanning.of}, then stopping…`
                    : `Scanning ${scanning.at} of ${scanning.of}…`}
            </span>
          )}
          {scanning ? (
            <>
              {mode === "running" && (
                <button
                  type="button"
                  onClick={() => setScanMode("pausing")}
                  className="min-h-[34px] rounded-ctl border border-line px-3 text-caption text-ink hover:bg-wash"
                >
                  Pause
                </button>
              )}
              {mode === "paused" && (
                <button
                  type="button"
                  onClick={() => setScanMode("running")}
                  className="min-h-[34px] rounded-ctl bg-signal-fill px-3 text-caption font-medium text-signal-ink hover:bg-signal-press"
                >
                  Continue
                </button>
              )}
              <button
                type="button"
                onClick={() => setScanMode("stopping")}
                disabled={mode === "stopping"}
                className="min-h-[34px] rounded-ctl border border-line px-3 text-caption text-ink hover:bg-wash disabled:opacity-50"
              >
                Stop
              </button>
            </>
          ) : (
            <button
              type="button"
              data-tour="scan"
              onClick={scanAll}
              disabled={rows.length === 0 || pending}
              className="min-h-[34px] rounded-ctl bg-raised px-3 text-caption font-medium text-ink transition-colors hover:bg-raised disabled:opacity-50"
            >
              Scan all
            </button>
          )}
        </div>
      </div>

      <form onSubmit={add} className="mb-3 flex gap-2">
        <input
          value={adding}
          onChange={(e) => setAdding(e.target.value.toUpperCase())}
          placeholder="Add a ticker"
          maxLength={10}
          autoCapitalize="characters"
          autoCorrect="off"
          spellCheck={false}
          aria-label="Add a ticker to your watchlist"
          className="min-h-[44px] flex-1 rounded-ctl border border-line bg-app px-3.5 tracking-wide text-ink uppercase outline-none transition-colors focus:border-signal"
        />
        <button
          type="submit"
          disabled={pending || !adding.trim()}
          className="min-h-[44px] shrink-0 rounded-ctl border border-line px-4 font-medium text-ink transition-colors hover:bg-wash disabled:opacity-50"
        >
          Add
        </button>
      </form>

      {error && (
        <p
          role="alert"
          className="mb-3 rounded-ctl border border-loss/40 bg-loss/10 px-3 py-2.5 text-body text-loss"
        >
          {error}
        </p>
      )}

      {rows.length === 0 ? (
        <p className="rounded-card border border-line bg-surface px-4 py-6 text-center text-body text-faint">
          No tickers yet. Add one above.
        </p>
      ) : (
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {rows.map((r) => (
            <li
              key={r.ticker}
              className="group relative rounded-card border border-line bg-surface p-3 transition-colors hover:border-line-strong"
            >
              <button
                type="button"
                onClick={() => onPick(r.ticker)}
                className="w-full text-left"
              >
                <div className="flex items-baseline justify-between gap-1">
                  <span className="text-body font-semibold tracking-tight text-ink">
                    {r.ticker}
                  </span>
                  {r.composite_score !== null && (
                    <span
                      className={`tnum text-caption font-semibold ${scoreTone(r.composite_score)}`}
                    >
                      {r.composite_score.toFixed(1)}
                    </span>
                  )}
                </div>

                {/* The symbol alone is hard to read across 23 cards —
                    BE, HIT and ONDS mean little at a glance. */}
                <p
                  className="mt-0.5 truncate text-micro text-faint"
                  title={r.company_name ?? undefined}
                >
                  {r.company_name ?? "\u00a0"}
                </p>

                <p className="tnum mt-1.5 text-caption text-ink">
                  {r.current_price > 0 ? (
                    currency(r.current_price)
                  ) : (
                    <span className="text-signal">no price</span>
                  )}
                </p>

                {r.verdict ? (
                  <span
                    className={`mt-2 inline-block rounded-full border px-2 py-0.5 text-micro font-medium ${verdictTone(r.verdict)}`}
                  >
                    {r.verdict}
                  </span>
                ) : (
                  <span className="mt-2 inline-block text-micro text-faint">
                    not analysed
                  </span>
                )}

                {r.change_since_pct !== null && (
                  <p
                    className={`tnum mt-1.5 text-micro ${
                      r.change_since_pct >= 0 ? "text-gain" : "text-loss"
                    }`}
                  >
                    {r.change_since_pct >= 0 ? "▲" : "▼"}{" "}
                    {Math.abs(r.change_since_pct).toFixed(1)}% since
                    {r.age_days !== null && r.age_days < 1
                      ? " today"
                      : r.age_days !== null
                        ? ` ${Math.floor(r.age_days)}d ago`
                        : ""}
                  </p>
                )}
              </button>

              <div className="absolute top-1.5 right-1.5 flex items-center">
                <QuoteButton ticker={r.ticker} />
              </div>

              <button
                type="button"
                onClick={() => remove(r.ticker)}
                aria-label={`Remove ${r.ticker} from your watchlist`}
                className="absolute right-1.5 bottom-1.5 rounded-full p-1.5 text-faint opacity-0 transition-opacity group-hover:opacity-100 hover:bg-wash hover:text-loss focus:opacity-100"
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  className="h-3.5 w-3.5"
                  aria-hidden="true"
                >
                  <path d="M6 6l12 12M18 6 6 18" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
    </>
  );
}
