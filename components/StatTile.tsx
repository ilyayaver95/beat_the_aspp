/**
 * components/StatTile.tsx
 * =======================
 * A single figure. Ports the st.metric() row at
 * pages/1_Portfolio.py:231-246.
 *
 * A bare number is the right form: no series, no comparison, so a chart
 * would add ink without meaning. The delta carries an arrow as well as a
 * colour so direction never rests on hue alone.
 */
import { pnlIcon } from "@/lib/format";

export function StatTile({
  label,
  value,
  delta,
  deltaTone = 0,
}: {
  label: string;
  value: string;
  delta?: string;
  deltaTone?: number;
}) {
  const tone =
    deltaTone > 0 ? "text-gain" : deltaTone < 0 ? "text-loss" : "text-ink-500";

  return (
    <div className="rounded-2xl border border-white/8 bg-ink-900 p-3.5 transition-colors hover:border-white/12">
      <p className="text-[11px] font-medium tracking-wide text-ink-500 uppercase">
        {label}
      </p>
      <p className="mt-1.5 text-[19px] leading-tight font-semibold text-ink-100 sm:text-xl">
        {value}
      </p>
      {delta && (
        <p className={`mt-1 flex items-center gap-1 text-[13px] ${tone}`}>
          <span aria-hidden="true">{pnlIcon(deltaTone)}</span>
          {delta}
        </p>
      )}
    </div>
  );
}

/**
 * The headline figure. One number gets to be big — making every tile
 * loud would mean none of them read first.
 */
export function HeroValue({
  value,
  delta,
  deltaPct,
  tone,
}: {
  value: string;
  delta: string;
  deltaPct: string;
  tone: number;
}) {
  const toneCls =
    tone > 0 ? "text-gain" : tone < 0 ? "text-loss" : "text-ink-400";

  return (
    <section className="relative overflow-hidden rounded-3xl border border-white/8 bg-gradient-to-b from-ink-850 to-ink-900 p-5 sm:p-6">
      {/* Soft accent bloom, purely decorative. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-24 -right-16 h-56 w-56 rounded-full bg-brand-500/12 blur-3xl"
      />
      <div className="relative">
        <p className="text-[11px] font-medium tracking-wide text-ink-500 uppercase">
          Portfolio value
        </p>
        <p className="mt-1 text-[38px] leading-none font-semibold tracking-tight text-ink-100 sm:text-5xl">
          {value}
        </p>
        <p className={`mt-2.5 flex items-center gap-2 text-[15px] ${toneCls}`}>
          <span aria-hidden="true">{pnlIcon(tone)}</span>
          <span className="tnum font-medium">{delta}</span>
          <span className="rounded-full bg-white/8 px-2 py-0.5 text-[13px] tnum">
            {deltaPct}
          </span>
        </p>
      </div>
    </section>
  );
}
