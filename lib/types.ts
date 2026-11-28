/**
 * lib/types.ts
 * ============
 * Shapes returned by the Python API. These mirror the dicts built in
 * portfolio_baseline_db.compute_combined_position() / enrich_with_price()
 * and services/portfolio_service.build_snapshot() — keep them in step
 * with those functions, which are the source of truth.
 */

export type Position = {
  ticker: string;
  current_qty: number;
  avg_cost_basis: number;
  current_price: number;
  current_value: number;
  cost_of_open_position: number;
  unrealized_pnl: number;
  realized_pnl: number;
  total_pnl: number;
  total_pnl_pct: number;
  cash_flow: number;
  total_buy_qty: number;
  total_sell_qty: number;
  baseline_qty: number;
  baseline_avg_cost: number;
  // Splits that happened while the position was held. When present,
  // every quantity and per-share figure above is in post-split shares,
  // and as_entered is the same position in the shares actually traded.
  splits?: { d: string; ratio: number; label: string }[];
  as_entered?: { qty: number; avg_cost: number };
};

export type Summary = {
  total_value: number;
  total_invested: number;
  total_gain: number;
  total_return_pct: number;
  total_cost: number;
  total_unreal: number;
  total_real: number;
  total_pnl: number;
  free_cash: number;
  open_positions: number;
  transfers_in: number;
  transfers_out: number;
};

export type Meta = { free_cash: number; as_of_date: string };

export type Snapshot = {
  positions: Position[];
  summary: Summary;
  meta: Meta;
};

export type Trade = {
  id: number;
  user_id: number;
  ticker: string;
  action: "BUY" | "SELL";
  trade_date: string;
  quantity: number;
  price_per_share: number;
  notes: string;
};

export type Transfer = {
  id: number;
  user_id: number;
  direction: "IN" | "OUT";
  transfer_date: string;
  amount: number;
  notes: string;
};
