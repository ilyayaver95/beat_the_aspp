/**
 * lib/format.ts
 * =============
 * Number formatting shared by the portfolio views. Mirrors the helpers
 * at pages/1_Portfolio.py:74-96 so the web app and Streamlit read the
 * same way.
 */

export const currency = (n: number): string =>
  n.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

/** Signed percentage, e.g. "+7.80%" — matches _fmt_pct(). */
export const percent = (n: number): string =>
  `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;

export const quantity = (n: number): string =>
  n.toLocaleString("en-US", { maximumFractionDigits: 4 });

/**
 * Tailwind text colour for a P&L figure — green up, red down, grey flat.
 * Ports _pnl_color(). These are ink colours for text, deliberately not
 * the categorical series hues: a number never borrows a series colour.
 */
export const pnlClass = (n: number): string =>
  n > 0 ? "text-emerald-400" : n < 0 ? "text-red-400" : "text-slate-400";

/** Ports _pnl_icon(). Pairs with the colour so it never reads by hue alone. */
export const pnlIcon = (n: number): string => (n > 0 ? "▲" : n < 0 ? "▼" : "—");
