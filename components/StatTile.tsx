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
    deltaTone > 0 ? "text-gain" : deltaTone < 0 ? "text-loss" : "text-faint";

  return (
    <div className="rounded-card border border-line bg-surface p-3.5 transition-colors hover:border-line-strong">
      <p className="text-micro font-medium tracking-wide text-faint uppercase">
        {label}
      </p>
      <p className="mt-1.5 text-title leading-tight font-semibold text-ink sm:text-title">
        {value}
      </p>
      {delta && (
        <p className={`mt-1 flex items-center gap-1 text-caption ${tone}`}>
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
    tone > 0 ? "text-gain" : tone < 0 ? "text-loss" : "text-muted";

  return (
    <section className="rounded-card border border-line bg-surface p-5 sm:p-6">
      <div className="relative">
        <p className="text-micro font-medium tracking-wide text-faint uppercase">
          Portfolio value
        </p>
        <p className="mt-1 text-display leading-none font-semibold tracking-tight text-ink sm:text-display">
          {value}
        </p>
        <p className={`mt-2.5 flex items-center gap-2 text-body ${toneCls}`}>
          <span aria-hidden="true">{pnlIcon(tone)}</span>
          <span className="tnum font-medium">{delta}</span>
          <span className="rounded-full bg-wash px-2 py-0.5 text-caption tnum">
            {deltaPct}
          </span>
        </p>
      </div>
    </section>
  );
}
