"""
services/trade_picture.py
=========================
"Trade Picture" data — one ticker's close-price history over the window
its trades span, with the user's own BUY/SELL executions marked, plus
the round-trip summary.

Extracted from trade_chart.py, which imports streamlit and plotly and so
cannot be reached from a Vercel function. This module returns plain JSON
and the React side draws it; the chart is 63 MB of plotly the API bundle
does not need.

The summary comes from the trades alone and is always returned, even when
Yahoo gives back no price history — the caller shows the numbers and
notes that the chart is unavailable.
"""

from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

import yfinance as yf
from cachetools import TTLCache

# Days of context before the first trade and after the last one.
PAD_BEFORE = 30
PAD_AFTER = 5

# Price history moves slowly; 30 minutes matches the old @st.cache_data.
_HIST_CACHE: TTLCache = TTLCache(maxsize=64, ttl=1800)
_HIST_LOCK = threading.Lock()


def parse_date(value) -> date | None:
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


def summarize(trades: list[dict]) -> dict:
    """Quantity-weighted buy/sell averages and the return between them."""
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
        "total_bought_qty": round(bought_qty, 6),
        "total_sold_qty": round(sold_qty, 6),
        "avg_buy_price": round(avg_buy, 4),
        "avg_sell_price": round(avg_sell, 4),
        "return_pct": round(return_pct, 2),
    }


_SPLIT_CACHE: TTLCache = TTLCache(maxsize=128, ttl=6 * 3600)


def fetch_splits(ticker: str) -> list[tuple[date, float]]:
    """
    (ex-date, ratio) for every split Yahoo knows, oldest first.

    The ratio is new shares per old share: 4.0 for a 4-for-1 forward
    split, 0.1 for a 1-for-10 reverse split. Empty on any Yahoo trouble,
    which leaves trades exactly as entered rather than guessing.
    """
    with _HIST_LOCK:
        hit = _SPLIT_CACHE.get(ticker)
    if hit is not None:
        return hit
    try:
        s = yf.Ticker(ticker).splits
        out = sorted(
            (ts.date(), float(r))
            for ts, r in zip(s.index, s.values)
            if float(r) > 0 and float(r) != 1.0
        )
    except Exception:
        return []
    with _HIST_LOCK:
        _SPLIT_CACHE[ticker] = out
    return out


def split_factor(when: date, splits: list[tuple[date, float]]) -> float:
    """
    How many of today's shares one share held on `when` became.

    Only splits whose ex-date is AFTER the trade count: a fill on the
    ex-date itself already traded at the post-split price.
    """
    f = 1.0
    for d, ratio in splits:
        if d > when:
            f *= ratio
    return f


def split_adjust_trades(
    ticker: str, trades: list[dict], splits: list[tuple[date, float]] | None = None
) -> list[dict]:
    """
    Restate trades in today's share terms — the terms Yahoo's history is in.

    Yahoo always back-adjusts closes for splits, but a trade is logged at
    the price actually paid. Without this a buy made before a 10-for-1
    split sits ten times above the line, squashes the y-axis, and a buy
    before / sell after reads as a 90% loss. Price is divided and
    quantity multiplied by the same factor, so cost is unchanged.

    Returns copies; each adjusted one keeps its original numbers under
    orig_price / orig_quantity and its factor under split_factor.
    """
    if splits is None:
        splits = fetch_splits(ticker.upper())
    if not splits:
        return list(trades)
    out = []
    for t in trades:
        when = parse_date(t.get("trade_date"))
        f = split_factor(when, splits) if when else 1.0
        if f == 1.0:
            out.append(t)
            continue
        try:
            qty = float(t.get("quantity") or 0.0)
            price = float(t.get("price_per_share") or 0.0)
        except (TypeError, ValueError):
            out.append(t)
            continue
        out.append({
            **t,
            "quantity": qty * f,
            "price_per_share": price / f,
            "orig_quantity": qty,
            "orig_price": price,
            "split_factor": f,
        })
    return out


def split_label(ratio: float) -> str:
    """'4:1' for a forward split, '1:10' for a reverse one."""
    if ratio >= 1:
        return f"{ratio:g}:1"
    return f"1:{1 / ratio:g}"


def _fetch_history(ticker: str, start_iso: str, end_iso: str) -> list[dict]:
    """Daily closes over a window. Empty list on any Yahoo trouble."""
    key = (ticker, start_iso, end_iso)
    with _HIST_LOCK:
        hit = _HIST_CACHE.get(key)
    if hit is not None:
        return hit

    try:
        df = yf.Ticker(ticker).history(start=start_iso, end=end_iso, interval="1d")
        if df is None or df.empty or "Close" not in df.columns:
            return []
        df = df[["Close"]].dropna()
        if df.empty:
            return []
        out = [
            {"d": ts.strftime("%Y-%m-%d"), "c": round(float(close), 4)}
            for ts, close in zip(df.index, df["Close"])
        ]
    except Exception:
        return []

    with _HIST_LOCK:
        _HIST_CACHE[key] = out
    return out


def build_trade_picture(ticker: str, trades: list[dict]) -> dict:
    """
    Return {series, markers, summary, ticker} for one ticker.

    `series` is empty when there are no trades to bound the window, or
    when Yahoo returns nothing — the summary stays valid either way.
    """
    splits = fetch_splits(ticker.upper())
    # Everything below — markers, averages, return — is in split-adjusted
    # terms so it lines up with the (always adjusted) price series.
    trades = split_adjust_trades(ticker, list(trades or []), splits)
    summary = summarize(trades)

    markers = []
    for t in trades:
        when = parse_date(t.get("trade_date"))
        if when is None:
            continue
        try:
            qty = float(t.get("quantity") or 0.0)
            price = float(t.get("price_per_share") or 0.0)
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        marker = {
            "d": when.isoformat(),
            "price": round(price, 4),
            "qty": round(qty, 6),
            "action": (t.get("action") or "BUY").upper(),
            "notes": (t.get("notes") or "").strip(),
        }
        if t.get("split_factor"):
            marker["orig_price"] = round(float(t["orig_price"]), 4)
            marker["orig_qty"] = round(float(t["orig_quantity"]), 6)
            marker["split_factor"] = round(float(t["split_factor"]), 6)
        markers.append(marker)

    if not markers:
        return {"ticker": ticker.upper(), "series": [], "markers": [],
                "splits": [], "summary": summary}

    trade_dates = [date.fromisoformat(m["d"]) for m in markers]
    start = min(trade_dates) - timedelta(days=PAD_BEFORE)
    if summary["total_sold_qty"] < summary["total_bought_qty"]:
        # Still holding — run to today so the open position is visible.
        end = date.today()
    else:
        # Closed round-trip; a little context past the exit is enough.
        end = min(date.today(), max(trade_dates) + timedelta(days=PAD_AFTER))
    # A same-day window returns nothing from Yahoo; always ask for tomorrow.
    end = max(end, start + timedelta(days=1)) + timedelta(days=1)

    series = _fetch_history(ticker.upper(), start.isoformat(), end.isoformat())
    # Splits inside the drawn window, so the chart can mark where the
    # adjustment applies.
    lo = series[0]["d"] if series else start.isoformat()
    hi = series[-1]["d"] if series else end.isoformat()
    window_splits = [
        {"d": d.isoformat(), "ratio": r, "label": split_label(r)}
        for d, r in splits
        if lo <= d.isoformat() <= hi
    ]
    return {
        "ticker": ticker.upper(),
        "series": series,
        "markers": sorted(markers, key=lambda m: m["d"]),
        "splits": window_splits,
        "summary": summary,
    }
