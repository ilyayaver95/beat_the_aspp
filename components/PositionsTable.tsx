/**
 * components/PositionsTable.tsx
 * =============================
 * Positions. Replaces the card grid at pages/1_Portfolio.py:264-295.
 *
 * Two presentations of the same data, chosen by viewport rather than by
 * a toggle:
 *   phone   — one row per position, ticker and value dominant.
 *   desktop — a real table, where columns of numbers can be compared.
 *
 * A 9-column table on a 390px iPhone would either overflow or shrink to
 * unreadable, and horizontal scrolling to see whether you are up or down
 * is not a design.
 */
import { QuoteButton } from "@/components/QuoteButton";
import { currency, percent, pnlClass, pnlIcon, quantity } from "@/lib/format";
import type { Position } from "@/lib/types";

function Row({ p }: { p: Position }) {
  const tone = pnlClass(p.total_pnl);
  return (
    <li className="flex items-center justify-between gap-3 px-4 py-3 transition-colors active:bg-white/5">
      <div className="min-w-0">
        <p className="flex items-center gap-1 font-semibold text-ink-100">
          {p.ticker}
          <QuoteButton ticker={p.ticker} />
        </p>
        <p className="tnum mt-0.5 text-[13px] text-ink-500">
          {quantity(p.current_qty)} @ {currency(p.avg_cost_basis)}
        </p>
      </div>
      <div className="shrink-0 text-right">
        <p className="tnum font-medium text-ink-100">
          {currency(p.current_value)}
        </p>
        <p className={`tnum mt-0.5 text-[13px] ${tone}`}>
          <span aria-hidden="true">{pnlIcon(p.total_pnl)}</span>{" "}
          {currency(p.total_pnl)}
          <span className="ml-1 opacity-70">{percent(p.total_pnl_pct)}</span>
        </p>
      </div>
    </li>
  );
}

export function PositionsTable({
  positions,
  title,
  emptyText,
}: {
  positions: Position[];
  title: string;
  emptyText: string;
}) {
  if (positions.length === 0) {
    return (
      <section>
        <h2 className="mb-2 px-1 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
          {title}
        </h2>
        <p className="rounded-2xl border border-white/8 bg-ink-900 px-4 py-6 text-center text-sm text-ink-500">
          {emptyText}
        </p>
      </section>
    );
  }

  return (
    <section>
      <h2 className="mb-2 flex items-baseline gap-2 px-1 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
        {title}
        <span className="text-ink-600 font-normal">{positions.length}</span>
      </h2>

      {/* Phone */}
      <ul className="divide-y divide-white/6 overflow-hidden rounded-2xl border border-white/8 bg-ink-900 lg:hidden">
        {positions.map((p) => (
          <Row key={p.ticker} p={p} />
        ))}
      </ul>

      {/* Desktop */}
      <div className="hidden overflow-hidden rounded-2xl border border-white/8 lg:block">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-white/8 bg-ink-850 text-[11px] tracking-wide text-ink-500 uppercase">
              <th className="px-4 py-2.5 text-left font-medium">Ticker</th>
              <th className="px-4 py-2.5 text-right font-medium">Qty</th>
              <th className="px-4 py-2.5 text-right font-medium">Avg cost</th>
              <th className="px-4 py-2.5 text-right font-medium">Price</th>
              <th className="px-4 py-2.5 text-right font-medium">Value</th>
              <th className="px-4 py-2.5 text-right font-medium">Unrealized</th>
              <th className="px-4 py-2.5 text-right font-medium">Realized</th>
              <th className="px-4 py-2.5 text-right font-medium">Total P&amp;L</th>
            </tr>
          </thead>
          <tbody className="bg-ink-900">
            {positions.map((p) => (
              <tr
                key={p.ticker}
                className="border-b border-white/5 transition-colors last:border-0 hover:bg-white/4"
              >
                <td className="px-4 py-2.5 font-semibold text-ink-100">
                  <span className="flex items-center gap-1">
                    {p.ticker}
                    <QuoteButton ticker={p.ticker} />
                  </span>
                </td>
                <td className="tnum px-4 py-2.5 text-right text-ink-300">
                  {quantity(p.current_qty)}
                </td>
                <td className="tnum px-4 py-2.5 text-right text-ink-400">
                  {currency(p.avg_cost_basis)}
                </td>
                <td className="tnum px-4 py-2.5 text-right text-ink-300">
                  {p.current_price > 0 ? (
                    currency(p.current_price)
                  ) : (
                    <span
                      className="text-amber-400"
                      title="No live price returned for this ticker"
                    >
                      n/a
                    </span>
                  )}
                </td>
                <td className="tnum px-4 py-2.5 text-right font-medium text-ink-100">
                  {currency(p.current_value)}
                </td>
                <td
                  className={`tnum px-4 py-2.5 text-right ${pnlClass(p.unrealized_pnl)}`}
                >
                  <span aria-hidden="true">{pnlIcon(p.unrealized_pnl)}</span>{" "}
                  {currency(p.unrealized_pnl)}
                </td>
                <td
                  className={`tnum px-4 py-2.5 text-right ${pnlClass(p.realized_pnl)}`}
                >
                  {currency(p.realized_pnl)}
                </td>
                <td
                  className={`tnum px-4 py-2.5 text-right ${pnlClass(p.total_pnl)}`}
                >
                  {currency(p.total_pnl)}
                  <span className="ml-1 text-xs opacity-70">
                    {percent(p.total_pnl_pct)}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
