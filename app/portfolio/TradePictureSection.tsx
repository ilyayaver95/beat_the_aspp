"use client";

/**
 * app/portfolio/TradePictureSection.tsx
 * =====================================
 * Ticker picker over the chart. Ports the "Trade Picture" block at
 * pages/1_Portfolio.py:382.
 *
 * The chart is fetched per ticker rather than all up front: each one is
 * a separate Yahoo history call, and loading seventeen to show one would
 * be slow and would risk the rate limit.
 */
import { useEffect, useState } from "react";

import { TradePicture, type Picture } from "@/components/TradePicture";

export function TradePictureSection({ tickers }: { tickers: string[] }) {
  const [active, setActive] = useState(tickers[0] ?? "");
  const [picture, setPicture] = useState<Picture | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Derived, not stored: we are loading whenever what is on screen is
  // not yet the selected ticker. Keeping it as state would mean a
  // synchronous setState inside the effect, which React 19 rightly
  // flags — it causes an extra render pass on every ticker change.
  const showing = picture?.ticker === active;
  const loading = !showing && error === null;

  useEffect(() => {
    if (!active) return;
    const ctrl = new AbortController();

    (async () => {
      try {
        const res = await fetch(
          `/api/trade-picture?ticker=${encodeURIComponent(active)}`,
          { signal: ctrl.signal },
        );
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.error ?? `Request failed (${res.status})`);
        }
        const data: Picture = await res.json();
        setPicture(data);
        setError(null);
      } catch (e) {
        // An abort is a ticker change, not a failure.
        if ((e as Error).name === "AbortError") return;
        setError((e as Error).message);
      }
    })();

    // Cancels in-flight work so a slower earlier response cannot
    // overwrite the ticker actually selected.
    return () => ctrl.abort();
  }, [active]);

  if (tickers.length === 0) return null;

  return (
    <section>
      <h2 className="mb-2 px-1 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
        Trade picture
      </h2>

      <div className="-mx-4 mb-3 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <div className="flex gap-1.5 pb-1">
          {tickers.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => {
                setActive(t);
                setError(null);
              }}
              aria-pressed={t === active}
              className={`min-h-[36px] shrink-0 rounded-full px-3.5 text-[13px] font-medium transition-colors ${
                t === active
                  ? "bg-brand-500 text-white"
                  : "bg-ink-800 text-ink-400 hover:text-ink-200"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <p
          role="alert"
          className="rounded-2xl border border-red-900/60 bg-red-950/50 px-4 py-3 text-sm text-red-300"
        >
          {error}
        </p>
      )}

      {!error && loading && !picture && (
        <div className="h-[300px] animate-pulse rounded-2xl border border-white/8 bg-ink-900" />
      )}

      {!error && picture && (
        <div className={loading ? "opacity-60 transition-opacity" : ""}>
          <TradePicture picture={picture} />
        </div>
      )}
    </section>
  );
}
