"use client";

/**
 * components/TradePicture.tsx
 * ===========================
 * One ticker's close price with the user's own executions marked.
 * Ports build_trade_picture() from trade_chart.py.
 *
 * Form: a line, because the job is change-over-time. Markers sit at the
 * price actually paid, so the gap between a marker and the line is the
 * position's move since that fill — the whole point of the chart.
 *
 * Drawn as inline SVG rather than a chart library: the data is a single
 * series and this keeps plotly out of both bundles.
 */
import { useId, useMemo, useState } from "react";

import { currency, percent } from "@/lib/format";

export type PicturePoint = { d: string; c: number };
export type PictureMarker = {
  d: string;
  price: number;
  qty: number;
  action: "BUY" | "SELL";
  notes: string;
  // Present only on fills made before a later split: price and qty
  // above are restated in today's shares, these are what was entered.
  orig_price?: number;
  orig_qty?: number;
  split_factor?: number;
};
export type PictureSplit = { d: string; ratio: number; label: string };
export type Picture = {
  ticker: string;
  series: PicturePoint[];
  markers: PictureMarker[];
  splits?: PictureSplit[];
  summary: {
    total_bought_qty: number;
    total_sold_qty: number;
    avg_buy_price: number;
    avg_sell_price: number;
    return_pct: number;
  };
};

const LINE = "#3987e5";
const BUY = "#34d399";
const SELL = "#f87171";

const W = 720;
const H = 260;
const PAD = { top: 18, right: 16, bottom: 32, left: 58 };

export function TradePicture({ picture }: { picture: Picture }) {
  const clipId = useId();
  const [hover, setHover] = useState<number | null>(null);
  const { series, markers, summary, ticker } = picture;
  const splits = picture.splits ?? [];
  const adjusted = markers.some((m) => m.split_factor);

  const geom = useMemo(() => {
    if (series.length < 2) return null;

    const times = series.map((p) => Date.parse(p.d));
    const t0 = times[0];
    const t1 = times[times.length - 1];

    // The y-range must cover the marker prices too, or a fill outside
    // the visible window would be clipped off the chart.
    const values = [...series.map((p) => p.c), ...markers.map((m) => m.price)];
    let lo = Math.min(...values);
    let hi = Math.max(...values);
    const pad = (hi - lo) * 0.12 || Math.max(hi * 0.05, 1);
    lo -= pad;
    hi += pad;

    const x = (t: number) =>
      PAD.left + ((t - t0) / (t1 - t0 || 1)) * (W - PAD.left - PAD.right);
    const y = (v: number) =>
      PAD.top + (1 - (v - lo) / (hi - lo || 1)) * (H - PAD.top - PAD.bottom);

    const line = series
      .map((p, i) => `${i === 0 ? "M" : "L"} ${x(times[i]).toFixed(1)} ${y(p.c).toFixed(1)}`)
      .join(" ");
    const area =
      `${line} L ${x(t1).toFixed(1)} ${H - PAD.bottom} ` +
      `L ${x(t0).toFixed(1)} ${H - PAD.bottom} Z`;

    // Four horizontal guides, labelled at the axis.
    const ticks = Array.from({ length: 4 }, (_, i) => {
      const v = lo + ((hi - lo) * (i + 0.5)) / 4;
      return { v, y: y(v) };
    });

    return { x, y, line, area, ticks, t0, t1, times };
  }, [series, markers]);

  const held = summary.total_sold_qty < summary.total_bought_qty;

  return (
    <figure className="rounded-card border border-line bg-surface p-4">
      <figcaption className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-base font-semibold text-ink">{ticker}</span>
        <span className="tnum text-caption text-faint">
          avg buy {currency(summary.avg_buy_price)}
        </span>
        {summary.total_sold_qty > 0 && (
          <>
            <span className="tnum text-caption text-faint">
              avg sell {currency(summary.avg_sell_price)}
            </span>
            <span
              className={`tnum text-caption ${
                summary.return_pct >= 0 ? "text-gain" : "text-loss"
              }`}
            >
              {percent(summary.return_pct)}
            </span>
          </>
        )}
        {held && (
          <span className="rounded-full bg-wash px-2 py-0.5 text-micro text-muted">
            still holding
          </span>
        )}
      </figcaption>

      {geom === null ? (
        <p className="py-8 text-center text-body text-faint">
          No price history available for this window — Yahoo returned nothing.
          The averages above still come from your own trades.
        </p>
      ) : (
        // chart-well: the palette inside was validated on this exact
        // dark surface, so it does not follow the theme.
        <div className="chart-well p-2">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="h-auto w-full"
            role="img"
            aria-label={`${ticker} close price with your buys and sells marked`}
          >
            <defs>
              <linearGradient id={`g-${clipId}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={LINE} stopOpacity="0.28" />
                <stop offset="100%" stopColor={LINE} stopOpacity="0" />
              </linearGradient>
            </defs>

            {geom.ticks.map((t) => (
              <g key={t.v}>
                <line
                  x1={PAD.left}
                  x2={W - PAD.right}
                  y1={t.y}
                  y2={t.y}
                  stroke="#ffffff"
                  strokeOpacity="0.06"
                />
                <text
                  x={PAD.left - 8}
                  y={t.y + 5}
                  textAnchor="end"
                  fontSize="15" fill="#96a1ba"
                >
                  {t.v.toFixed(0)}
                </text>
              </g>
            ))}

            <path d={geom.area} fill={`url(#g-${clipId})`} />
            <path
              d={geom.line}
              fill="none"
              stroke={LINE}
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
            />

            {/* Split ex-dates: everything left of a line is restated in
                post-split shares, so say where that happens. */}
            {splits.map((s) => {
              const sx = geom.x(Date.parse(s.d));
              return (
                <g key={`split-${s.d}`} pointerEvents="none">
                  <line
                    x1={sx}
                    x2={sx}
                    y1={PAD.top}
                    y2={H - PAD.bottom}
                    stroke="#fbbf24"
                    strokeOpacity="0.7"
                    strokeDasharray="4 4"
                  />
                  <text
                    x={sx + 5}
                    y={PAD.top + 12}
                    fontSize="14"
                    fill="#fbbf24"
                  >
                    {s.label} split
                  </text>
                </g>
              );
            })}

            {/* First and last date, so the window is readable. */}
            <text
              x={PAD.left}
              y={H - 9}
              fontSize="15" fill="#96a1ba"
            >
              {series[0].d}
            </text>
            <text
              x={W - PAD.right}
              y={H - 9}
              textAnchor="end"
              fontSize="15" fill="#96a1ba"
            >
              {series[series.length - 1].d}
            </text>

            {markers.map((m, i) => {
              const cx = geom.x(Date.parse(m.d));
              const cy = geom.y(m.price);
              const buy = m.action === "BUY";
              const color = buy ? BUY : SELL;
              // Triangles point the way the trade went: up for a buy.
              const s = 6;
              const tri = buy
                ? `${cx},${cy - s} ${cx - s},${cy + s * 0.7} ${cx + s},${cy + s * 0.7}`
                : `${cx},${cy + s} ${cx - s},${cy - s * 0.7} ${cx + s},${cy - s * 0.7}`;
              return (
                <g
                  key={`${m.d}-${i}`}
                  onMouseEnter={() => setHover(i)}
                  onMouseLeave={() => setHover(null)}
                  className="cursor-pointer"
                >
                  {/* Invisible, generous hit target. */}
                  <circle cx={cx} cy={cy} r="14" fill="transparent" />
                  <polygon
                    points={tri}
                    fill={color}
                    stroke="#0b0f1c"
                    strokeWidth="1.5"
                    opacity={hover === null || hover === i ? 1 : 0.45}
                  />
                </g>
              );
            })}

            {hover !== null && markers[hover] && (
              <g pointerEvents="none">
                {(() => {
                  const m = markers[hover];
                  const cx = geom.x(Date.parse(m.d));
                  const cy = geom.y(m.price);
                  const label = `${m.action} ${m.qty} @ ${currency(m.price)}`;
                  const sub = [
                    m.d,
                    m.split_factor
                      ? `entered ${m.orig_qty} @ ${currency(m.orig_price ?? 0)} pre-split`
                      : "",
                    m.notes,
                  ]
                    .filter(Boolean)
                    .join(" · ");
                  const hasSub = Boolean(m.notes || m.split_factor);
                  const w = Math.max(190, label.length * 9.2, hasSub ? sub.length * 8.2 : 0);
                  // Flip the tooltip when near the right edge.
                  const bx = Math.min(Math.max(cx - w / 2, 4), W - w - 4);
                  const by = cy > 80 ? cy - 52 : cy + 18;
                  return (
                    <>
                      <rect
                        x={bx}
                        y={by}
                        width={w}
                        height={hasSub ? 46 : 30}
                        rx="6"
                        fill="#151d31"
                        stroke="#ffffff"
                        strokeOpacity="0.14"
                      />
                      <text x={bx + 8} y={by + 16} fontSize="16" className="fill-white">
                        {label}
                      </text>
                      <text
                        x={bx + 8}
                        y={by + (hasSub ? 37 : 19)}
                        fontSize="15" fill="#96a1ba"
                      >
                        {hasSub ? sub : ""}
                      </text>
                    </>
                  );
                })()}
              </g>
            )}
          </svg>
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-micro text-faint">
        <span className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0 w-0 border-x-[5px] border-b-[8px] border-x-transparent"
            style={{ borderBottomColor: BUY }}
          />
          Buy
        </span>
        <span className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0 w-0 border-x-[5px] border-t-[8px] border-x-transparent"
            style={{ borderTopColor: SELL }}
          />
          Sell
        </span>
        {adjusted && (
          <span>
            Pre-split fills are shown in today&apos;s shares so they line up
            with the price — hover one for what you entered.
          </span>
        )}
      </div>
    </figure>
  );
}
