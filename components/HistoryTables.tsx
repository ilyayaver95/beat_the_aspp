"use client";

/**
 * components/HistoryTables.tsx
 * ============================
 * Trade and transfer history. Ports the two st.data_editor blocks at
 * pages/1_Portfolio.py:746 and :842.
 *
 * Delete is here; editing a past row is not. Correcting a fill is rare,
 * and an inline editable grid on a phone is a poor way to do it —
 * deleting and re-adding is two taps and cannot half-apply.
 *
 * Rows read as a list on a phone and as a table on desktop, the same
 * split the positions view uses.
 */
import { useState, useTransition } from "react";

import { deleteTrade, deleteTransfer } from "@/app/portfolio/actions";
import { currency, quantity } from "@/lib/format";
import type { Trade, Transfer } from "@/lib/types";

function DeleteButton({
  onDelete,
  label,
}: {
  onDelete: () => Promise<{ error?: string }>;
  label: string;
}) {
  const [pending, startTransition] = useTransition();
  const [armed, setArmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (error) {
    return <span className="text-[12px] text-loss">{error}</span>;
  }

  // Two taps, no modal. A dialog for deleting one row is heavy, but a
  // single tap on a small target next to real money is too easy to hit
  // by accident.
  if (!armed) {
    return (
      <button
        type="button"
        onClick={() => setArmed(true)}
        aria-label={`Delete ${label}`}
        className="rounded-lg px-2 py-1 text-[12px] text-ink-500 transition-colors hover:bg-white/6 hover:text-loss"
      >
        Delete
      </button>
    );
  }

  return (
    <span className="flex items-center gap-1">
      <button
        type="button"
        disabled={pending}
        onClick={() =>
          startTransition(async () => {
            const res = await onDelete();
            if (res?.error) setError(res.error);
          })
        }
        className="rounded-lg bg-loss/15 px-2 py-1 text-[12px] font-medium text-loss disabled:opacity-50"
      >
        {pending ? "…" : "Confirm"}
      </button>
      <button
        type="button"
        onClick={() => setArmed(false)}
        className="rounded-lg px-2 py-1 text-[12px] text-ink-500 hover:text-ink-300"
      >
        Cancel
      </button>
    </span>
  );
}

export function HistoryTables({
  trades,
  transfers,
}: {
  trades: Trade[];
  transfers: Transfer[];
}) {
  const [tab, setTab] = useState<"trades" | "transfers">("trades");
  const rows = tab === "trades" ? trades.length : transfers.length;

  return (
    <section>
      <h2 className="mb-2 px-1 text-[13px] font-semibold tracking-wide text-ink-400 uppercase">
        History
      </h2>

      <div className="overflow-hidden rounded-2xl border border-white/8 bg-ink-900">
        <div className="flex gap-1 border-b border-white/8 p-1">
          {(["trades", "transfers"] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`min-h-[38px] flex-1 rounded-lg px-3 text-sm transition-colors ${
                tab === t
                  ? "bg-ink-700 font-medium text-ink-100"
                  : "text-ink-500 hover:text-ink-300"
              }`}
            >
              {t === "trades" ? "Trades" : "Transfers"}
              <span className="ml-1.5 text-[12px] opacity-70">
                {t === "trades" ? trades.length : transfers.length}
              </span>
            </button>
          ))}
        </div>

        {rows === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-ink-500">
            No {tab} recorded yet.
          </p>
        ) : tab === "trades" ? (
          <ul className="divide-y divide-white/6">
            {trades.map((t) => (
              <li
                key={t.id}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="flex items-center gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                        t.action === "BUY"
                          ? "bg-gain/15 text-gain"
                          : "bg-loss/15 text-loss"
                      }`}
                    >
                      {t.action}
                    </span>
                    <span className="font-semibold text-ink-100">{t.ticker}</span>
                  </p>
                  <p className="tnum mt-0.5 text-[13px] text-ink-500">
                    {quantity(t.quantity)} @ {currency(t.price_per_share)} ·{" "}
                    {t.trade_date}
                  </p>
                  {t.notes && (
                    <p className="mt-0.5 truncate text-[12px] text-ink-600 italic">
                      {t.notes}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <span className="tnum font-medium text-ink-100">
                    {currency(t.quantity * t.price_per_share)}
                  </span>
                  <DeleteButton
                    label={`${t.action} ${t.ticker} on ${t.trade_date}`}
                    onDelete={() => deleteTrade(t.id)}
                  />
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <ul className="divide-y divide-white/6">
            {transfers.map((x) => (
              <li
                key={x.id}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="flex items-center gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                        x.direction === "IN"
                          ? "bg-gain/15 text-gain"
                          : "bg-loss/15 text-loss"
                      }`}
                    >
                      {x.direction === "IN" ? "DEPOSIT" : "WITHDRAW"}
                    </span>
                  </p>
                  <p className="tnum mt-0.5 text-[13px] text-ink-500">
                    {x.transfer_date}
                  </p>
                  {x.notes && (
                    <p className="mt-0.5 truncate text-[12px] text-ink-600 italic">
                      {x.notes}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <span className="tnum font-medium text-ink-100">
                    {currency(x.amount)}
                  </span>
                  <DeleteButton
                    label={`transfer on ${x.transfer_date}`}
                    onDelete={() => deleteTransfer(x.id)}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
