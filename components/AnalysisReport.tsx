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
        <span className="text-[13px] text-ink-400">
          {label} <span className="text-ink-600">{weight}</span>
        </span>
        <span className={`tnum text-[15px] font-semibold ${scoreTone(score)}`}>
          {score.toFixed(1)}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/8">
        <div
          className="h-full rounded-full bg-brand-500"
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
      <h3 className="mb-2 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
        {title}
      </h3>
      <ul className="space-y-1.5">
        {items.map((it, i) => (
          <li key={i} className="flex gap-2.5 text-sm leading-relaxed text-ink-300">
            <span
              aria-hidden="true"
              className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-600"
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
      <section className="relative overflow-hidden rounded-3xl border border-white/8 bg-gradient-to-b from-ink-850 to-ink-900 p-5">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 -right-16 h-52 w-52 rounded-full bg-brand-500/10 blur-3xl"
        />
        <div className="relative">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-2xl font-semibold tracking-tight text-ink-100">
              {f.ticker}
            </h2>
            <span className="truncate text-sm text-ink-500">
              {f.company_name}
            </span>
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-3 py-1 text-[13px] font-semibold ${verdictTone(f.verdict)}`}
            >
              {f.verdict}
            </span>
            <span className="tnum rounded-full bg-white/8 px-3 py-1 text-[13px] text-ink-300">
              {f.composite_score?.toFixed(1)} / 10
            </span>
            <span className="tnum rounded-full bg-white/8 px-3 py-1 text-[13px] text-ink-300">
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
                <dt className="text-[11px] tracking-wide text-ink-500 uppercase">
                  {k}
                </dt>
                <dd className="mt-0.5 truncate text-[15px] font-medium text-ink-100">
                  {v}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="rounded-2xl border border-white/8 bg-ink-900 p-5">
        <h3 className="mb-4 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
          Agent scores
        </h3>
        <div className="space-y-3.5">
          <ScoreMeter label="Fundamental" score={f.fundamental_score} weight="45%" />
          <ScoreMeter label="Technical" score={f.technical_score} weight="35%" />
          <ScoreMeter label="Sentiment" score={f.sentiment_score} weight="20%" />
        </div>
      </section>

      {f.analyst_thesis && (
        <section className="rounded-2xl border border-white/8 bg-ink-900 p-5">
          <h3 className="mb-2 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
            Thesis
          </h3>
          <p className="text-sm leading-relaxed whitespace-pre-line text-ink-200">
            {f.analyst_thesis}
          </p>
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {f.bull_case && (
          <section className="rounded-2xl border border-emerald-500/20 bg-emerald-500/5 p-5">
            <h3 className="mb-2 text-[13px] font-semibold tracking-wide text-emerald-400 uppercase">
              Bull case
            </h3>
            <p className="text-sm leading-relaxed text-ink-300">{f.bull_case}</p>
          </section>
        )}
        {f.bear_case && (
          <section className="rounded-2xl border border-red-500/20 bg-red-500/5 p-5">
            <h3 className="mb-2 text-[13px] font-semibold tracking-wide text-red-400 uppercase">
              Bear case
            </h3>
            <p className="text-sm leading-relaxed text-ink-300">{f.bear_case}</p>
          </section>
        )}
      </div>

      <section className="grid gap-5 rounded-2xl border border-white/8 bg-ink-900 p-5 lg:grid-cols-3">
        <Bullets title="Opportunities" items={f.key_opportunities} />
        <Bullets title="Risks" items={f.key_risks} />
        <Bullets title="Watch for" items={f.watch_for} />
      </section>

      <p className="px-1 text-[12px] leading-relaxed text-ink-600">
        Generated by an LLM from public market data. Not investment advice —
        verify anything you act on.
      </p>
    </article>
  );
}
