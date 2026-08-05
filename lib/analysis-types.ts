/**
 * lib/analysis-types.ts
 * =====================
 * Shapes returned by the analysis endpoints. These mirror
 * models/report.py — keep them in step with the pydantic models, which
 * are the source of truth.
 */

export type FinalReport = {
  ticker: string;
  company_name: string;
  report_date: string;
  technical_score: number;
  fundamental_score: number;
  sentiment_score: number;
  composite_score: number;
  verdict: string;
  confidence_pct: number;
  time_horizon: string;
  current_price: number;
  price_target: string | null;
  analyst_thesis: string;
  key_opportunities: string[];
  key_risks: string[];
  bull_case: string;
  bear_case: string;
  watch_for: string[];
};

export type Analysis = {
  ticker: string;
  analysis_date: string;
  age_days?: number | null;
  final: FinalReport;
  technical: Record<string, unknown>;
  fundamental: Record<string, unknown>;
  sentiment: Record<string, unknown>;
};

export type AnalysisSummary = {
  ticker: string;
  analysis_date: string;
  verdict: string;
  composite_score: number | null;
  current_price: number | null;
};

export type Quota = { used: number; limit: number; remaining: number };

/**
 * Verdict → tone. Verdicts are a five-point ordinal scale, so they get
 * an ordered ramp rather than arbitrary hues, and every chip carries its
 * own text so the colour is never the only signal.
 */
export function verdictTone(verdict: string): string {
  const v = (verdict || "").toUpperCase();
  if (v.includes("STRONG BUY")) return "bg-emerald-500/18 text-emerald-300 border-emerald-500/30";
  if (v.includes("BUY")) return "bg-emerald-500/12 text-emerald-400 border-emerald-500/25";
  if (v.includes("STRONG SELL")) return "bg-red-500/18 text-red-300 border-red-500/30";
  if (v.includes("SELL")) return "bg-red-500/12 text-red-400 border-red-500/25";
  return "bg-white/8 text-ink-300 border-white/12";
}

export function scoreTone(score: number | null | undefined): string {
  if (score === null || score === undefined) return "text-ink-500";
  if (score >= 7) return "text-gain";
  if (score <= 4) return "text-loss";
  return "text-amber-400";
}
