/**
 * components/AnalysisReport.tsx
 * =============================
 * The rendered verdict. Ports the report card from app.py.
 *
 * The three agent scores are shown as meters rather than a chart: three
 * values on a fixed 0–10 scale is a comparison of magnitudes against a
 * known maximum, which a bar reads faster than any plot, and a chart of
 * three numbers is mostly chrome.
 */
import { currency } from "@/lib/format";
import {
  scoreTone,
  verdictTone,
  type Analysis,
} from "@/lib/analysis-types";

function ScoreMeter({
  label,
  score,
  weight,
}: {
  label: string;
  score: number;
  weight: string;
}) {
  const pct = Math.max(0, Math.min(100, (score / 10) * 100));
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <span className="text-caption text-muted">
          {label} <span className="text-faint">{weight}</span>
        </span>
        <span className={`tnum text-body font-semibold ${scoreTone(score)}`}>
          {score.toFixed(1)}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-wash">
        <div
          className="h-full rounded-full bg-signal-fill"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (!items?.length) return null;
  return (
    <div>
      <h3 className="mb-2 text-caption font-semibold tracking-wide text-muted uppercase">
        {title}
      </h3>
      <ul className="space-y-1.5">
        {items.map((it, i) => (
          <li key={i} className="flex gap-2.5 text-body leading-relaxed text-ink">
            <span
              aria-hidden="true"
              className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-faint"
            />
            {it}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AnalysisReport({ analysis }: { analysis: Analysis }) {
  const f = analysis.final;
  const age = analysis.age_days;

  return (
    <article className="space-y-4">
      <section className="rounded-card border border-line bg-surface p-5">
        <div className="relative">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-headline font-semibold tracking-tight text-ink">
              {f.ticker}
            </h2>
            <span className="truncate text-body text-faint">
              {f.company_name}
            </span>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-3 py-1 text-caption font-semibold ${verdictTone(f.verdict)}`}
            >
              {f.verdict}
            </span>
            <span className="tnum rounded-full bg-wash px-3 py-1 text-caption text-ink">
              {f.composite_score?.toFixed(1)} / 10
            </span>
            <span className="tnum rounded-full bg-wash px-3 py-1 text-caption text-ink">
              {f.confidence_pct?.toFixed(0)}% confidence
            </span>
          </div>

          <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Price", currency(f.current_price)],
              ["Target", f.price_target || "—"],
              ["Horizon", f.time_horizon || "—"],
              [
                "Analysed",
                age === null || age === undefined
                  ? f.report_date
                  : age < 1
                    ? "today"
                    : `${Math.floor(age)}d ago`,
              ],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-micro tracking-wide text-faint uppercase">
                  {k}
                </dt>
                <dd className="mt-0.5 truncate text-body font-medium text-ink">
                  {v}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="rounded-card border border-line bg-surface p-5">
        <h3 className="mb-4 text-caption font-semibold tracking-wide text-muted uppercase">
          Agent scores
        </h3>
        <div className="space-y-3.5">
          <ScoreMeter label="Fundamental" score={f.fundamental_score} weight="45%" />
          <ScoreMeter label="Technical" score={f.technical_score} weight="35%" />
          <ScoreMeter label="Sentiment" score={f.sentiment_score} weight="20%" />
        </div>
      </section>

      {f.analyst_thesis && (
        <section className="rounded-card border border-line bg-surface p-5">
          <h3 className="mb-2 text-caption font-semibold tracking-wide text-muted uppercase">
            Thesis
          </h3>
          <p className="text-body leading-relaxed whitespace-pre-line text-ink">
            {f.analyst_thesis}
          </p>
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {f.bull_case && (
          <section className="rounded-card border border-emerald-500/20 bg-emerald-500/5 p-5">
            <h3 className="mb-2 text-caption font-semibold tracking-wide text-emerald-400 uppercase">
              Bull case
            </h3>
            <p className="text-body leading-relaxed text-ink">{f.bull_case}</p>
          </section>
        )}
        {f.bear_case && (
          <section className="rounded-card border border-red-500/20 bg-red-500/5 p-5">
            <h3 className="mb-2 text-caption font-semibold tracking-wide text-loss uppercase">
              Bear case
            </h3>
            <p className="text-body leading-relaxed text-ink">{f.bear_case}</p>
          </section>
        )}
      </div>

      <section className="grid gap-5 rounded-card border border-line bg-surface p-5 lg:grid-cols-3">
        <Bullets title="Opportunities" items={f.key_opportunities} />
        <Bullets title="Risks" items={f.key_risks} />
        <Bullets title="Watch for" items={f.watch_for} />
      </section>

      <p className="px-1 text-caption leading-relaxed text-faint">
        Generated by an LLM from public market data. Not investment advice —
        verify anything you act on.
      </p>
    </article>
  );
}
