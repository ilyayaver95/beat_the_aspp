import { redirect } from "next/navigation";

import { AllocationDonut } from "@/components/AllocationDonut";
import { HistoryTables } from "@/components/HistoryTables";
import { AppShell } from "@/components/AppShell";
import { PositionsTable } from "@/components/PositionsTable";
import { HeroValue, StatTile } from "@/components/StatTile";
import { TradeForms } from "@/components/TradeForms";
import { currency, percent } from "@/lib/format";
import { PyApiError, pyFetch } from "@/lib/pyapi";
import type { Snapshot, Trade, Transfer } from "@/lib/types";

import { TradePictureSection } from "./TradePictureSection";

/**
 * The Portfolio page. Ports pages/1_Portfolio.py.
 *
 * force-dynamic because the snapshot embeds live prices — a cached
 * render would show stale money.
 */
export const dynamic = "force-dynamic";

export default async function PortfolioPage() {
  let snapshot: Snapshot;
  let trades: Trade[];
  let transfers: Transfer[];
  try {
    // One round trip each, in parallel — they are independent.
    [snapshot, trades, transfers] = await Promise.all([
      pyFetch<Snapshot>("/api/py/snapshot"),
      pyFetch<Trade[]>("/api/py/trades"),
      pyFetch<Transfer[]>("/api/py/transfers"),
    ]);
  } catch (err) {
    if (err instanceof PyApiError && err.status === 401) redirect("/login");
    throw err;
  }

  const { summary, positions, meta } = snapshot;
  const open = positions.filter((p) => p.current_qty > 0);
  const closed = positions.filter((p) => p.current_qty === 0);
  const today = new Date().toISOString().slice(0, 10);

  // Cash belongs in the allocation picture — a portfolio that is 30%
  // cash should look it, which a holdings-only view hides.
  const withCash = [
    ...open.map((p) => ({ label: p.ticker, value: p.current_value })),
    ...(summary.free_cash > 0
      ? [{ label: "Cash", value: summary.free_cash }]
      : []),
  ];

  const subtitle = [
    meta.as_of_date && `Since ${meta.as_of_date}`,
    `${summary.open_positions} positions`,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <AppShell title="Portfolio" subtitle={subtitle} backHref="/">
      <div className="space-y-4">
        <div data-tour="hero">
        <HeroValue
          value={currency(summary.total_value)}
          delta={currency(summary.total_gain)}
          deltaPct={percent(summary.total_return_pct)}
          tone={summary.total_gain}
        />
        </div>

        <section data-tour="tiles" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label="Invested" value={currency(summary.total_invested)} />
          <StatTile label="Free cash" value={currency(summary.free_cash)} />
          <StatTile
            label="Unrealized"
            value={currency(summary.total_unreal)}
            deltaTone={summary.total_unreal}
          />
          <StatTile
            label="Realized"
            value={currency(summary.total_real)}
            deltaTone={summary.total_real}
          />
        </section>

        <div data-tour="positions">
        <PositionsTable
          positions={open}
          title="Open positions"
          emptyText="No open positions yet. Add a trade below to get started."
        />
        </div>

        <section className="grid gap-4 lg:grid-cols-2">
          <AllocationDonut
            title="Allocation — holdings"
            slices={open.map((p) => ({
              label: p.ticker,
              value: p.current_value,
            }))}
          />
          <AllocationDonut
            title="Allocation — including cash"
            slices={withCash}
          />
        </section>

        <div data-tour="trade-picture">
        <TradePictureSection
          tickers={Array.from(
            new Set([
              ...open.map((p) => p.ticker),
              ...trades.map((t) => t.ticker),
            ]),
          ).sort()}
        />
        </div>

        {/* The Add tab in the bottom nav jumps here. */}
        <section id="add" data-tour="add" className="scroll-mt-24">
          <h2 className="mb-2 px-1 text-caption font-semibold tracking-wide text-muted uppercase">
            Record activity
          </h2>
          <TradeForms today={today} />
        </section>

        <div data-tour="history">
          <HistoryTables trades={trades} transfers={transfers} />
        </div>

        {closed.length > 0 && (
          <PositionsTable
            positions={closed}
            title="Closed positions"
            emptyText=""
          />
        )}
      </div>
    </AppShell>
  );
}
