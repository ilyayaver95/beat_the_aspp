"""
trade_chart.py
==============
"Trade Picture" — a price chart for one ticker with the user's own BUY/SELL
executions overlaid, plus the round-trip summary shown above it.

Used by pages/1_Portfolio.py, which may pass a synthetic BUY (notes="baseline")
standing in for a baseline holding, so trade dicts are read defensively with
.get() — only action, trade_date, quantity and price_per_share are assumed.

The summary is computed from the trades alone and is always returned, even when
Yahoo gives us no price history (in which case the figure is None and the caller
shows a rate-limit warning).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

# Same palette the portfolio pages use for gains/losses.
_GREEN = "#2ecc71"
_RED = "#e74c3c"
_LINE = "#5b8def"
_MUTED = "#aaaaaa"

# Days of context to show before the first trade and after the last one.
_PAD_BEFORE = 30
_PAD_AFTER = 5


def _parse_date(value) -> date | None:
    """Accept the 'YYYY-MM-DD' strings the DB stores, plus date/datetime."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _summarize(trades: list[dict]) -> dict:
    """Quantity-weighted buy/sell averages and the realized return between them."""
    bought_qty = sold_qty = 0.0
    buy_cost = sell_proceeds = 0.0

    for t in trades:
        try:
            qty = float(t.get("quantity") or 0.0)
            price = float(t.get("price_per_share") or 0.0)
        except (TypeError, ValueError):
            continue
        if qty <= 0:
            continue
        if (t.get("action") or "").upper() == "SELL":
            sold_qty += qty
            sell_proceeds += qty * price
        else:
            bought_qty += qty
            buy_cost += qty * price

    avg_buy = buy_cost / bought_qty if bought_qty > 0 else 0.0
    avg_sell = sell_proceeds / sold_qty if sold_qty > 0 else 0.0
    return_pct = (
        (avg_sell - avg_buy) / avg_buy * 100.0
        if avg_buy > 0 and sold_qty > 0
        else 0.0
    )

    return {
        "total_bought_qty": bought_qty,
        "total_sold_qty": sold_qty,
        "avg_buy_price": avg_buy,
        "avg_sell_price": avg_sell,
        "return_pct": return_pct,
    }


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_history(ticker: str, start_iso: str, end_iso: str) -> pd.DataFrame | None:
    """Daily candles over a window. Cached 30 min; None on any Yahoo trouble."""
    try:
        df = yf.Ticker(ticker).history(start=start_iso, end=end_iso, interval="1d")
        if df is None or df.empty or "Close" not in df.columns:
            return None
        df = df[["Close"]].dropna()
        if df.empty:
            return None
        # yfinance hands back a tz-aware index; plotting wants naive dates.
        idx = pd.to_datetime(df.index)
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_localize(None)
        df.index = idx
        return df
    except Exception:
        return None


def _marker_trace(trades: list[dict], action: str) -> go.Scatter | None:
    """One trace for all BUYs or all SELLs, plotted at their execution prices."""
    xs: list[date] = []
    ys: list[float] = []
    labels: list[str] = []

    for t in trades:
        if (t.get("action") or "").upper() != action:
            continue
        when = _parse_date(t.get("trade_date"))
        if when is None:
            continue
        try:
            qty = float(t.get("quantity") or 0.0)
            price = float(t.get("price_per_share") or 0.0)
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        xs.append(when)
        ys.append(price)
        note = (t.get("notes") or "").strip()
        pre = (
            f"<br>entered {float(t['orig_quantity']):.4g} @ "
            f"${float(t['orig_price']):,.2f} pre-split"
            if t.get("split_factor") else ""
        )
        labels.append(
            f"{qty:.4g} @ ${price:,.2f}" + pre + (f"<br><i>{note}</i>" if note else "")
        )

    if not xs:
        return None

    is_buy = action == "BUY"
    return go.Scatter(
        x=xs,
        y=ys,
        mode="markers",
        name="BUY" if is_buy else "SELL",
        marker=dict(
            symbol="triangle-up" if is_buy else "triangle-down",
            size=14,
            color=_GREEN if is_buy else _RED,
            line=dict(color="#1a1a2e", width=1),
        ),
        customdata=labels,
        hovertemplate=(
            f"<b>{'BUY' if is_buy else 'SELL'}</b> %{{x|%Y-%m-%d}}"
            "<br>%{customdata}<extra></extra>"
        ),
    )


def build_trade_picture(
    ticker: str, trades: list[dict]
) -> tuple[go.Figure | None, dict]:
    """
    Build the trade-picture figure and summary for one ticker.

    Returns (fig, summary). `fig` is None when there is no price history to draw
    — the summary is still valid, since it comes from the trades themselves.
    """
    # Yahoo's closes are split-adjusted; restate pre-split fills the same
    # way or they float far off the line (see services/trade_picture.py).
    from services.trade_picture import fetch_splits, split_adjust_trades, split_label
    splits = fetch_splits(ticker.upper())
    trades = split_adjust_trades(ticker, list(trades or []), splits)
    summary = _summarize(trades)

    trade_dates = [d for d in (_parse_date(t.get("trade_date")) for t in trades) if d]
    if not trade_dates:
        return None, summary

    start = min(trade_dates) - timedelta(days=_PAD_BEFORE)
    if summary["total_sold_qty"] < summary["total_bought_qty"]:
        # Still holding — run the chart to today so the open position is visible.
        end = date.today()
    else:
        # Fully closed round-trip; a little context past the exit is enough.
        end = min(date.today(), max(trade_dates) + timedelta(days=_PAD_AFTER))
    # A same-day window returns nothing from Yahoo; always ask for tomorrow.
    end = max(end, start + timedelta(days=1)) + timedelta(days=1)

    hist = _fetch_history(ticker.upper(), start.isoformat(), end.isoformat())
    if hist is None:
        return None, summary

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=hist.index,
        y=hist["Close"],
        mode="lines",
        name="Close",
        line=dict(color=_LINE, width=2),
        hovertemplate="%{x|%Y-%m-%d}<br>$%{y:,.2f}<extra></extra>",
    ))

    for action in ("BUY", "SELL"):
        trace = _marker_trace(trades, action)
        if trace is not None:
            fig.add_trace(trace)

    lo, hi = hist.index.min().date(), hist.index.max().date()
    for d, ratio in splits:
        if lo <= d <= hi:
            fig.add_vline(
                x=datetime.combine(d, datetime.min.time()).timestamp() * 1000,
                line=dict(color="#fbbf24", width=1, dash="dash"),
                annotation_text=f"{split_label(ratio)} split",
                annotation_position="top right",
                annotation_font=dict(color="#fbbf24", size=11),
            )

    # Reference lines for the averages the caller shows as metrics.
    if summary["avg_buy_price"] > 0:
        fig.add_hline(
            y=summary["avg_buy_price"], line=dict(color=_GREEN, width=1, dash="dot"),
            annotation_text=f"avg buy ${summary['avg_buy_price']:,.2f}",
            annotation_position="top left",
            annotation_font=dict(color=_GREEN, size=11),
        )
    if summary["avg_sell_price"] > 0:
        fig.add_hline(
            y=summary["avg_sell_price"], line=dict(color=_RED, width=1, dash="dot"),
            annotation_text=f"avg sell ${summary['avg_sell_price']:,.2f}",
            annotation_position="bottom left",
            annotation_font=dict(color=_RED, size=11),
        )

    fig.update_layout(
        title=dict(text=f"{ticker.upper()} — your trades", x=0.5, xanchor="center",
                   font=dict(size=14, color="#eee")),
        height=420,
        margin=dict(t=50, b=30, l=10, r=10),
        showlegend=True,
        legend=dict(orientation="h", x=0, y=1.06, font=dict(color="#ddd", size=11)),
        hovermode="closest",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#eee"),
        xaxis=dict(showgrid=False, color=_MUTED, rangeslider=dict(visible=False)),
        yaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.08)",
                   color=_MUTED, tickprefix="$"),
    )
    return fig, summary
