"use client";

/**
 * app/analysis/AnalysisClient.tsx
 * ===============================
 * Run an analysis, browse the ones already stored. Ports the ticker box
 * and results panel from app.py.
 *
 * A run is three agent LLM calls plus a synthesis — roughly 15–60
 * seconds — so the button reports progress instead of just spinning,
 * and the request is never fired twice.
 */
import { useState } from "react";

import { ProgressTape } from "@/components/ProgressTape";

import { AnalysisReport } from "@/components/AnalysisReport";
import { CostPanel, type Costs } from "@/components/CostPanel";

import { FavoritesGrid, type GridRow } from "./FavoritesGrid";
import { ProviderPicker, effectiveModel, type Provider } from "./ProviderPicker";

export type { Provider };
import {
  scoreTone,
  verdictTone,
  type Analysis,
  type AnalysisSummary,
  type Quota,
} from "@/lib/analysis-types";

type HistoryRow = {
  id: number;
  analysis_date: string;
  verdict: string | null;
  composite_score: number | null;
  current_price: number | null;
  has_report: boolean;
};

export function AnalysisClient({
  initialStored,
  initialQuota,
  initialFavorites,
  initialCosts,
  costsAllScope,
  providers: initialProviders,
}: {
  initialStored: AnalysisSummary[];
  initialQuota: Quota | null;
  initialFavorites: GridRow[];
  initialCosts: Costs | null;
  costsAllScope?: boolean;
  providers: Provider[];
}) {
  const [ticker, setTicker] = useState("");
  // Held in state so saving a key or a balance can redraw the dots
  // without reloading the page.
  const [providers, setProviders] = useState(initialProviders);
  // Merge by id: a balance update sends back one provider, a key save
  // sends back all of them.
  const mergeProviders = (incoming: Provider[]) =>
    setProviders((prev) =>
      prev.map((p) => incoming.find((i) => i.id === p.id) ?? p),
    );
  // Default to the first provider that actually has a key behind it,
  // rather than assuming Groq is configured.
  const usable = providers.filter((p) => p.available);
  const [provider, setProvider] = useState(
    (usable[0] ?? providers[0])?.id ?? "groq",
  );
  const [model, setModel] = useState("");
  const active = providers.find((p) => p.id === provider);
  const runModel = effectiveModel(active, model);
  const providerReady = Boolean(active?.available);
  // Past runs for whatever is on screen, so an old verdict can be
  // reopened instead of being lost when the next run overwrites it.
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [entryId, setEntryId] = useState<number | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [stored, setStored] = useState(initialStored);
  const [quota, setQuota] = useState(initialQuota);
  const [busy, setBusy] = useState<"idle" | "running" | "loading">("idle");
  const [error, setError] = useState<string | null>(null);
  // The full report is the same document the local app writes to
  // reports/, rendered in an iframe. The summary is the condensed card.
  const [view, setView] = useState<"report" | "summary">("report");

  async function open(t: string) {
    setBusy("loading");
    setError(null);
    try {
      const res = await fetch(`/api/analysis?ticker=${encodeURIComponent(t)}`);
      const body = await res.json();
      if (!res.ok) throw new Error(body.error ?? `Request failed (${res.status})`);
      setAnalysis(body);
      setEntryId(null);
      loadHistory(t);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("idle");
    }
  }

  async function run(t: string) {
    const clean = t.trim().toUpperCase();
    if (!clean) return;
    setBusy("running");
    setError(null);
    try {
      const res = await fetch("/api/analysis", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: clean, provider, model: runModel }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error ?? `Request failed (${res.status})`);
      setAnalysis(body);

      // Refresh the sidebar and the remaining-runs counter.
      const [listRes, qRes] = await Promise.all([
        fetch("/api/analysis"),
        fetch("/api/analysis-quota"),
      ]);
      if (listRes.ok) setStored(await listRes.json());
      if (qRes.ok) setQuota(await qRes.json());
      setEntryId(null);
      loadHistory(clean);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy("idle");
    }
  }

  async function loadHistory(t: string) {
    try {
      const res = await fetch(
        `/api/analysis-history?ticker=${encodeURIComponent(t)}`,
      );
      setHistory(res.ok ? await res.json() : []);
    } catch {
      setHistory([]);
    }
  }

  const running = busy === "running";

  // limit 0 = the deployment runs uncapped; never disable for quota.
  const outOfRuns = quota !== null && quota.limit > 0 && quota.remaining <= 0;

  return (
    <>
      <ProgressTape active={running} />
    <div className="space-y-4">
      <section data-tour="run" className="rounded-card border border-line bg-surface p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(ticker);
          }}
          className="space-y-3"
        >
          <div className="flex gap-2">
            <input
              value={ticker}
              onChange={(e) => setTicker(e.target.value.toUpperCase())}
              placeholder="NVDA"
              maxLength={10}
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
              aria-label="Ticker"
              className="min-h-[48px] w-full rounded-ctl border border-line bg-app px-3.5 font-medium tracking-wide text-ink uppercase outline-none transition-colors focus:border-signal"
            />
            <button
              type="submit"
              disabled={running || !ticker.trim() || outOfRuns || !providerReady}
              title={providerReady ? undefined : `Add a ${active?.label ?? ""} key below first`}
              className="min-h-[48px] shrink-0 rounded-ctl bg-signal-fill px-5 font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99] disabled:opacity-40"
            >
              {running ? "Running…" : "Analyse"}
            </button>
          </div>

          {quota && quota.limit > 0 && (
            <p className="text-caption text-faint">
              {quota.remaining} of {quota.limit} runs left today
            </p>
          )}
        </form>

        <div className="mt-3">
          <ProviderPicker
            providers={providers}
            onProviders={mergeProviders}
            provider={provider}
            onProvider={setProvider}
            model={model}
            onModel={setModel}
          />
        </div>

        {running && (
          <p className="mt-3 rounded-ctl border border-line bg-app px-3 py-2.5 text-body text-ink">
            Running three agents and a synthesis for{" "}
            <strong>{ticker.trim().toUpperCase()}</strong>. This usually takes
            15–60 seconds — leave the page open.
          </p>
        )}

        {error && (
          <p
            role="alert"
            className="mt-3 rounded-ctl border border-loss/40 bg-loss/10 px-3 py-2.5 text-body text-loss"
          >
            {error}
          </p>
        )}
      </section>

      <FavoritesGrid
        initial={initialFavorites}
        onPick={(t) => {
          setTicker(t);
          open(t);
        }}
        onScan={async (t) => {
          try {
            const res = await fetch("/api/analysis", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ ticker: t, provider, model: runModel }),
            });
            if (res.ok) return null;
            const body = await res.json().catch(() => ({}));
            return `${t}: ${body.error ?? res.status}`;
          } catch (e) {
            return `${t}: ${(e as Error).message}`;
          }
        }}
      />

      {analysis && (
        <section>
          <div className="mb-2 flex items-center justify-between gap-2 px-1">
            <h2 className="text-caption font-semibold tracking-wide text-muted uppercase">
              {analysis.final.ticker} report
            </h2>
            <div className="flex gap-1 rounded-ctl bg-surface p-1">
              {(
                [
                  ["report", "Full report"],
                  ["summary", "Summary"],
                ] as const
              ).map(([v, label]) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setView(v)}
                  className={`min-h-[32px] rounded-ctl px-3 text-caption transition-colors ${
                    view === v
                      ? "bg-raised font-medium text-ink"
                      : "text-faint hover:text-ink"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {view === "report" ? (
            <div className="overflow-hidden rounded-card border border-line bg-white">
              <iframe
                key={entryId ?? analysis.final.ticker}
                src={
                  entryId
                    ? `/api/report?entry_id=${entryId}`
                    : `/api/report?ticker=${encodeURIComponent(analysis.final.ticker)}`
                }
                title={`${analysis.final.ticker} analysis report`}
                // The report is our own generated document, but it is
                // still sandboxed: it only needs scripts to draw its
                // chart, never forms, popups or top-level navigation.
                sandbox="allow-scripts"
                className="h-[80vh] w-full border-0"
              />
            </div>
          ) : (
            <AnalysisReport analysis={analysis} />
          )}
        </section>
      )}

      {analysis && history.length > 1 && (
        <section>
          <h2 className="mb-2 px-1 text-caption font-semibold tracking-wide text-muted uppercase">
            Past runs for {analysis.final.ticker}
          </h2>
          <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
            <div className="flex gap-1.5 pb-1">
              {history.map((h, i) => (
                <button
                  key={h.id}
                  type="button"
                  onClick={() => setEntryId(i === 0 ? null : h.id)}
                  disabled={!h.has_report}
                  title={h.has_report ? undefined : "This run has no stored report"}
                  className={`min-h-[36px] shrink-0 rounded-full px-3 text-caption transition-colors disabled:opacity-40 ${
                    (i === 0 && entryId === null) || entryId === h.id
                      ? "bg-signal-fill text-signal-ink"
                      : "bg-raised text-muted hover:text-ink"
                  }`}
                >
                  {h.analysis_date.slice(0, 16)}
                  {h.composite_score !== null && (
                    <span className="ml-1.5 opacity-70">
                      {h.composite_score.toFixed(1)}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>
        </section>
      )}

      <CostPanel initial={initialCosts} canSeeAll={costsAllScope} />

      {stored.length > 0 && (
        <section>
          <h2 className="mb-2 px-1 text-caption font-semibold tracking-wide text-muted uppercase">
            Previously analysed
          </h2>
          <ul className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface">
            {stored.map((s) => (
              <li key={s.ticker}>
                <button
                  type="button"
                  onClick={() => open(s.ticker)}
                  className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors hover:bg-wash"
                >
                  <span className="min-w-0">
                    <span className="block font-semibold text-ink">
                      {s.ticker}
                    </span>
                    <span className="block text-caption text-faint">
                      {s.analysis_date}
                    </span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    <span
                      className={`tnum text-body font-semibold ${scoreTone(s.composite_score)}`}
                    >
                      {s.composite_score?.toFixed(1) ?? "—"}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-caption font-medium ${verdictTone(s.verdict)}`}
                    >
                      {s.verdict}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
    </>
  );
}
