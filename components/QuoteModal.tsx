"use client";

/**
 * components/QuoteModal.tsx
 * =========================
 * Live quote for one ticker, opened from a button beside it.
 *
 * A modal rather than window.open: a real popup is blocked by default on
 * iOS Safari, loses the session on some configurations, and cannot be
 * dismissed by swiping. This renders as a centred dialog on desktop and
 * a bottom sheet on a phone, which is what a native app would do.
 *
 * Rendered through a PORTAL to document.body. The trigger sits inside a
 * table cell and inside the phone list, which is display:none at desktop
 * widths — rendering in place put the overlay in a hidden subtree and it
 * collapsed to 0x0. A portal also escapes the overflow-hidden wrappers
 * and any stacking context an ancestor creates.
 *
 * Refreshes every 15 seconds while open — matching the server's cache
 * TTL, so polling faster would only re-read the same value.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { currency } from "@/lib/format";

export type Quote = {
  ticker: string;
  ok: boolean;
  price?: number;
  previous_close?: number | null;
  change?: number | null;
  change_pct?: number | null;
  open?: number | null;
  day_high?: number | null;
  day_low?: number | null;
  year_high?: number | null;
  year_low?: number | null;
  year_change_pct?: number | null;
  fifty_day_average?: number | null;
  two_hundred_day_average?: number | null;
  volume?: number | null;
  avg_volume_10d?: number | null;
  market_cap?: number | null;
  currency?: string;
  exchange?: string;
  fetched_at?: string;
  series?: { t: string; c: number }[];
};

const compact = (n: number | null | undefined) => {
  if (n === null || n === undefined) return "—";
  const a = Math.abs(n);
  if (a >= 1e12) return `${(n / 1e12).toFixed(2)}T`;
  if (a >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return n.toFixed(0);
};

const money = (n: number | null | undefined) =>
  n === null || n === undefined ? "—" : currency(n);

/** Where the price sits inside a low–high band, as a percentage. */
function bandPct(v?: number | null, lo?: number | null, hi?: number | null) {
  if (v == null || lo == null || hi == null || hi <= lo) return null;
  return Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));
}

function Sparkline({ points, up }: { points: { c: number }[]; up: boolean }) {
  if (points.length < 2) return null;
  const w = 320;
  const h = 64;
  const vals = points.map((p) => p.c);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const span = hi - lo || 1;
  const d = points
    .map((p, i) => {
      const x = (i / (points.length - 1)) * w;
      const y = h - ((p.c - lo) / span) * h;
      return `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(" ");
  const stroke = up ? "#34d399" : "#f87171";
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-16 w-full" aria-hidden="true">
      <path
        d={`${d} L ${w} ${h} L 0 ${h} Z`}
        fill={stroke}
        opacity="0.10"
      />
      <path d={d} fill="none" stroke={stroke} strokeWidth="2" strokeLinejoin="round" />
    </svg>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5">
      <dt className="text-[13px] text-ink-500">{label}</dt>
      <dd className="tnum text-[13px] font-medium text-ink-200">{value}</dd>
    </div>
  );
}

export function QuoteModal({
  ticker,
  onClose,
}: {
  ticker: string;
  onClose: () => void;
}) {
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const ctrl = new AbortController();

    // Declared inside the effect and only ever awaited, so no state is
    // set synchronously during render — which React 19 rightly flags.
    async function load() {
      try {
        const res = await fetch(
          `/api/quote?ticker=${encodeURIComponent(ticker)}`,
          { signal: ctrl.signal },
        );
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        setQuote(body);
        setError(null);
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        setError((e as Error).message);
      }
    }

    void load();
    // 15s matches the server-side cache TTL — polling faster would only
    // re-read the same cached value.
    const id = setInterval(() => void load(), 15_000);
    return () => {
      clearInterval(id);
      ctrl.abort();
    };
  }, [ticker]);

  // Escape closes, and focus moves into the dialog so a keyboard user is
  // not left tabbing through the page behind it.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    dialogRef.current?.focus();
    // Stop the page behind from scrolling under the sheet on iOS.
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);

  const up = (quote?.change ?? 0) >= 0;
  const tone = up ? "text-gain" : "text-loss";
  const dayPos = bandPct(quote?.price, quote?.day_low, quote?.day_high);
  const yearPos = bandPct(quote?.price, quote?.year_low, quote?.year_high);

  // document is undefined during the server render; the modal only ever
  // exists after a click, so skipping that pass costs nothing.
  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 backdrop-blur-sm sm:items-center"
      onClick={onClose}
      role="presentation"
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={`${ticker} live quote`}
        onClick={(e) => e.stopPropagation()}
        className="pb-safe max-h-[88dvh] w-full max-w-md overflow-y-auto rounded-t-3xl border border-white/10 bg-ink-900 p-5 outline-none sm:rounded-3xl"
      >
        {/* Grab handle — the affordance that says "swipe me away". */}
        <div
          aria-hidden="true"
          className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/15 sm:hidden"
        />

        <div className="mb-4 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold text-ink-100">{ticker}</h2>
            {quote?.exchange && (
              <p className="text-[12px] text-ink-500">
                {quote.exchange} · {quote.currency}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mt-1 -mr-1 rounded-full p-2 text-ink-400 transition-colors hover:bg-white/8 hover:text-ink-100"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              className="h-5 w-5"
              aria-hidden="true"
            >
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </button>
        </div>

        {error && (
          <p role="alert" className="text-sm text-loss">
            {error}
          </p>
        )}

        {!error && !quote && (
          <div className="space-y-3">
            <div className="h-10 w-40 animate-pulse rounded bg-white/6" />
            <div className="h-16 animate-pulse rounded bg-white/6" />
          </div>
        )}

        {quote && !quote.ok && (
          <p className="py-6 text-center text-sm text-ink-400">
            No live data for {ticker}. The symbol may be delisted, wrong, or
            Yahoo may be rate-limiting.
          </p>
        )}

        {quote?.ok && (
          <>
            <p className="text-[34px] leading-none font-semibold tracking-tight text-ink-100">
              {money(quote.price)}
            </p>
            <p className={`mt-1.5 flex items-center gap-2 text-[15px] ${tone}`}>
              <span aria-hidden="true">{up ? "▲" : "▼"}</span>
              <span className="tnum">{money(quote.change)}</span>
              <span className="tnum rounded-full bg-white/8 px-2 py-0.5 text-[13px]">
                {quote.change_pct === null || quote.change_pct === undefined
                  ? "—"
                  : `${quote.change_pct > 0 ? "+" : ""}${quote.change_pct.toFixed(2)}%`}
              </span>
            </p>

            {quote.series && quote.series.length > 1 && (
              <div className="mt-3">
                <Sparkline points={quote.series} up={up} />
              </div>
            )}

            {/* Where today's price sits in its day and 52-week range. */}
            {[
              ["Day range", dayPos, quote.day_low, quote.day_high],
              ["52-week range", yearPos, quote.year_low, quote.year_high],
            ].map(([label, pos, lo, hi]) =>
              pos === null ? null : (
                <div key={label as string} className="mt-4">
                  <div className="mb-1 flex justify-between text-[12px] text-ink-500">
                    <span className="tnum">{money(lo as number)}</span>
                    <span>{label as string}</span>
                    <span className="tnum">{money(hi as number)}</span>
                  </div>
                  <div className="relative h-1.5 rounded-full bg-white/8">
                    <div
                      className="absolute top-1/2 h-3 w-0.5 -translate-y-1/2 rounded-full bg-ink-100"
                      style={{ left: `${pos as number}%` }}
                    />
                  </div>
                </div>
              ),
            )}

            <dl className="mt-4 divide-y divide-white/6 border-t border-white/6">
              <Row label="Open" value={money(quote.open)} />
              <Row label="Previous close" value={money(quote.previous_close)} />
              <Row label="Volume" value={compact(quote.volume)} />
              <Row label="Avg volume (10d)" value={compact(quote.avg_volume_10d)} />
              <Row label="Market cap" value={compact(quote.market_cap)} />
              <Row label="50-day avg" value={money(quote.fifty_day_average)} />
              <Row label="200-day avg" value={money(quote.two_hundred_day_average)} />
              <Row
                label="1-year change"
                value={
                  quote.year_change_pct === null || quote.year_change_pct === undefined
                    ? "—"
                    : `${quote.year_change_pct > 0 ? "+" : ""}${quote.year_change_pct.toFixed(1)}%`
                }
              />
            </dl>

            <p className="mt-3 text-center text-[11px] text-ink-600">
              Updates every 15 seconds while open.
            </p>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
