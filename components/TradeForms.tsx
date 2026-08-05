"use client";

/**
 * components/TradeForms.tsx
 * ========================
 * Add-trade and add-transfer forms, tabbed. Ports the two st.form
 * blocks at pages/1_Portfolio.py:607-700.
 *
 * useActionState surfaces the server action's result inline, so a
 * rejected value shows the Python validator's own message next to the
 * form instead of a generic failure.
 */
import { useActionState, useState } from "react";

import { addTrade, addTransfer, type ActionState } from "@/app/portfolio/actions";

const EMPTY: ActionState = {};

const field =
  "w-full rounded-xl border border-white/10 bg-ink-950 px-3 py-2.5 text-ink-100 outline-none transition-colors focus:border-brand-500";
const label = "mb-1.5 block text-[13px] font-medium text-ink-400";

function Feedback({ state }: { state: ActionState }) {
  if (state.error) {
    return (
      <p
        role="alert"
        className="rounded-xl border border-red-900/60 bg-red-950/50 px-3 py-2 text-sm text-red-300"
      >
        {state.error}
      </p>
    );
  }
  if (state.ok) {
    return (
      <p className="rounded-xl border border-emerald-900/60 bg-emerald-950/40 px-3 py-2 text-sm text-emerald-300">
        {state.ok}
      </p>
    );
  }
  return null;
}

function SubmitButton({ pending, children }: { pending: boolean; children: string }) {
  return (
    <button
      type="submit"
      disabled={pending}
      className="min-h-[46px] w-full rounded-xl bg-brand-500 px-3 font-medium text-white transition hover:bg-brand-600 active:scale-[0.99] disabled:opacity-50"
    >
      {pending ? "Saving…" : children}
    </button>
  );
}

export function TradeForms({ today }: { today: string }) {
  const [tab, setTab] = useState<"trade" | "transfer">("trade");
  const [tradeState, tradeAction, tradePending] = useActionState(addTrade, EMPTY);
  const [xferState, xferAction, xferPending] = useActionState(addTransfer, EMPTY);

  return (
    <section className="rounded-2xl border border-white/8 bg-ink-900 p-4">
      <div className="mb-4 flex gap-1 rounded-xl bg-ink-950 p-1">
        {(["trade", "transfer"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`min-h-[40px] flex-1 rounded-lg px-3 text-sm transition ${
              tab === t
                ? "bg-ink-700 font-medium text-ink-100"
                : "text-ink-500 hover:text-ink-300"
            }`}
          >
            {t === "trade" ? "Add trade" : "Add transfer"}
          </button>
        ))}
      </div>

      {tab === "trade" ? (
        <form action={tradeAction} className="space-y-3">
          <div>
            <label className={label} htmlFor="t-ticker">Ticker</label>
            <input id="t-ticker" name="ticker" required maxLength={10}
              className={`${field} uppercase`} placeholder="NVDA" />
          </div>

          <fieldset>
            <legend className={label}>Action</legend>
            <div className="flex gap-2">
              {(["BUY", "SELL"] as const).map((a, i) => (
                <label key={a} className="flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-md min-h-[44px] border border-white/10 bg-ink-950 px-3 text-sm text-ink-300 transition-colors has-[:checked]:border-brand-500 has-[:checked]:bg-brand-500/12 has-[:checked]:text-ink-100">
                  <input type="radio" name="action" value={a} defaultChecked={i === 0} className="accent-slate-300" />
                  {a}
                </label>
              ))}
            </div>
          </fieldset>

          <div>
            <label className={label} htmlFor="t-date">Trade date</label>
            <input id="t-date" name="trade_date" type="date" required
              defaultValue={today} className={field} />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={label} htmlFor="t-qty">Quantity</label>
              <input id="t-qty" name="quantity" type="number" step="any" min="0"
                required className={field} />
            </div>
            <div>
              <label className={label} htmlFor="t-price">Price / share</label>
              <input id="t-price" name="price_per_share" type="number" step="any"
                min="0" required className={field} />
            </div>
          </div>

          <div>
            <label className={label} htmlFor="t-notes">Notes</label>
            <input id="t-notes" name="notes" maxLength={500} className={field} />
          </div>

          <Feedback state={tradeState} />
          <SubmitButton pending={tradePending}>Record trade</SubmitButton>
        </form>
      ) : (
        <form action={xferAction} className="space-y-3">
          <fieldset>
            <legend className={label}>Direction</legend>
            <div className="flex gap-2">
              {(["IN", "OUT"] as const).map((d, i) => (
                <label key={d} className="flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-md min-h-[44px] border border-white/10 bg-ink-950 px-3 text-sm text-ink-300 transition-colors has-[:checked]:border-brand-500 has-[:checked]:bg-brand-500/12 has-[:checked]:text-ink-100">
                  <input type="radio" name="direction" value={d} defaultChecked={i === 0} className="accent-slate-300" />
                  {d === "IN" ? "Deposit" : "Withdraw"}
                </label>
              ))}
            </div>
          </fieldset>

          <div>
            <label className={label} htmlFor="x-date">Date</label>
            <input id="x-date" name="transfer_date" type="date" required
              defaultValue={today} className={field} />
          </div>

          <div>
            <label className={label} htmlFor="x-amount">Amount</label>
            <input id="x-amount" name="amount" type="number" step="any" min="0"
              required className={field} />
          </div>

          <div>
            <label className={label} htmlFor="x-notes">Notes</label>
            <input id="x-notes" name="notes" maxLength={500} className={field} />
          </div>

          <Feedback state={xferState} />
          <SubmitButton pending={xferPending}>Record transfer</SubmitButton>
        </form>
      )}
    </section>
  );
}
