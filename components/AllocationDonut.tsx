"use client";

/**
 * components/AllocationDonut.tsx
 * ==============================
 * Part-to-whole allocation. Ports _allocation_pie() at
 * pages/1_Portfolio.py:99.
 *
 * Two deliberate departures from the Streamlit original:
 *
 * 1. Only the top 7 holdings get their own colour; the rest fold into a
 *    neutral "Other". The categorical palette has 8 validated slots, and
 *    a 9th series is never a generated hue. With 17 positions the
 *    original pie also produced slices too thin to read or label.
 * 2. The legend carries the value and share as text. Identity never
 *    depends on colour alone, which also covers the colour-vision case.
 *
 * Palette: the validated dark categorical steps. Verified against this
 * page's surface (#0f172a) — all 7 pass the lightness band, chroma
 * floor, CVD separation, normal-vision floor and 3:1 contrast.
 */
import { useId, useState } from "react";

import { currency } from "@/lib/format";

const SERIES = [
  "#3987e5", // blue
  "#d95926", // orange
  "#199e70", // aqua
  "#c98500", // yellow
  "#d55181", // magenta
  "#008300", // green
  "#9085e9", // violet
] as const;
const OTHER = "#4b5675"; // neutral — not a series hue, so it never reads as one

export type Slice = { label: string; value: number };

/** Polar → cartesian on the donut's centre. */
function point(cx: number, cy: number, r: number, angle: number) {
  const a = ((angle - 90) * Math.PI) / 180;
  return [cx + r * Math.cos(a), cy + r * Math.sin(a)] as const;
}

function arcPath(
  cx: number,
  cy: number,
  rOuter: number,
  rInner: number,
  start: number,
  end: number,
) {
  const large = end - start > 180 ? 1 : 0;
  const [x1, y1] = point(cx, cy, rOuter, end);
  const [x2, y2] = point(cx, cy, rOuter, start);
  const [x3, y3] = point(cx, cy, rInner, start);
  const [x4, y4] = point(cx, cy, rInner, end);
  return [
    `M ${x1} ${y1}`,
    `A ${rOuter} ${rOuter} 0 ${large} 0 ${x2} ${y2}`,
    `L ${x3} ${y3}`,
    `A ${rInner} ${rInner} 0 ${large} 1 ${x4} ${y4}`,
    "Z",
  ].join(" ");
}

export function AllocationDonut({
  title,
  slices,
  maxSeries = 7,
}: {
  title: string;
  slices: Slice[];
  maxSeries?: number;
}) {
  const titleId = useId();
  const [hover, setHover] = useState<number | null>(null);

  const positive = slices.filter((s) => s.value > 0);
  if (positive.length === 0) {
    return (
      <figure className="rounded-card border border-line bg-surface p-4">
        <figcaption className="text-caption font-semibold uppercase tracking-wide text-muted">
          {title}
        </figcaption>
        <p className="mt-6 mb-6 text-center text-body text-faint">
          Nothing to allocate yet.
        </p>
      </figure>
    );
  }

  const sorted = [...positive].sort((a, b) => b.value - a.value);
  const head = sorted.slice(0, maxSeries);
  const tail = sorted.slice(maxSeries);
  const data: Array<Slice & { color: string }> = [
    ...head.map((s, i) => ({ ...s, color: SERIES[i] })),
    ...(tail.length
      ? [
          {
            label: `Other (${tail.length})`,
            value: tail.reduce((sum, s) => sum + s.value, 0),
            color: OTHER,
          },
        ]
      : []),
  ];

  const total = data.reduce((sum, s) => sum + s.value, 0);
  const size = 220;
  const cx = size / 2;
  const cy = size / 2;
  const rOuter = 100;
  const rInner = 62;

  let cursor = 0;
  const arcs = data.map((s, i) => {
    const sweep = (s.value / total) * 360;
    const seg = { ...s, start: cursor, end: cursor + sweep, index: i };
    cursor += sweep;
    return seg;
  });

  const active = hover === null ? null : arcs[hover];

  return (
    <figure className="rounded-card border border-line bg-surface p-4">
      <figcaption
        id={titleId}
        className="mb-3 text-caption font-semibold uppercase tracking-wide text-muted"
      >
        {title}
      </figcaption>

      <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-start">
        {/* chart-well: series colours are validated against this dark
            surface; the legend beside it themes normally. */}
        <svg
          viewBox={`0 0 ${size} ${size}`}
          className="chart-well h-[220px] w-[220px] shrink-0 p-1"
          role="img"
          aria-labelledby={titleId}
        >
          {arcs.map((a) => (
            <path
              key={a.label}
              d={arcPath(cx, cy, rOuter, rInner, a.start, a.end)}
              fill={a.color}
              /* 2px surface-coloured ring = the gap between segments */
              stroke="#0b0f1c"
              strokeWidth={2}
              opacity={hover === null || hover === a.index ? 1 : 0.35}
              onMouseEnter={() => setHover(a.index)}
              onMouseLeave={() => setHover(null)}
              className="cursor-pointer transition-opacity"
            >
              <title>{`${a.label}: ${currency(a.value)} (${((a.value / total) * 100).toFixed(1)}%)`}</title>
            </path>
          ))}

          {/* Centre reads the hovered slice, else the total. */}
          <text
            x={cx}
            y={cy - 4}
            textAnchor="middle"
            fill="#f2f5fb" fontSize="15" fontWeight="600"
          >
            {active
              ? `${((active.value / total) * 100).toFixed(1)}%`
              : currency(total).replace(/\.\d\d$/, "")}
          </text>
          <text
            x={cx}
            y={cy + 14}
            textAnchor="middle"
            fill="#96a1ba" fontSize="11"
          >
            {active ? active.label : "total"}
          </text>
        </svg>

        {/* Legend doubles as the table view — value and share in text. */}
        <ul className="w-full space-y-1">
          {arcs.map((a) => (
            <li
              key={a.label}
              onMouseEnter={() => setHover(a.index)}
              onMouseLeave={() => setHover(null)}
              className={`flex items-center gap-2 rounded px-1.5 py-0.5 text-body transition-colors ${
                hover === a.index ? "bg-wash" : ""
              }`}
            >
              <span
                aria-hidden="true"
                className="h-2.5 w-2.5 shrink-0 rounded-sm"
                style={{ backgroundColor: a.color }}
              />
              <span className="min-w-0 flex-1 truncate text-ink">
                {a.label}
              </span>
              <span className="tnum text-faint">
                {((a.value / total) * 100).toFixed(1)}%
              </span>
              <span className="w-24 text-right tnum text-ink">
                {currency(a.value)}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  );
}
