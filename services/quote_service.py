"""
services/quote_service.py
=========================
A single ticker's live quote, for the popup opened from a watchlist card
or a portfolio row.

Separate from portfolio_service.fetch_prices, which deliberately returns
only last price for many tickers at once. This is the opposite shape:
everything worth showing about ONE ticker, fetched on demand.

Cached briefly. The popup polls while it is open, and several people
watching the same ticker should not each hit Yahoo — quotes move far
slower than a refresh loop asks for them.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

import yfinance as yf
from cachetools import TTLCache

# 15s: fresh enough to feel live, slow enough that an open popup and a
# room full of users cost a handful of upstream calls per minute.
_QUOTE_CACHE: TTLCache = TTLCache(maxsize=256, ttl=15)
_LOCK = threading.Lock()

# Intraday shape is a different, slower call — worth its own longer TTL.
_SPARK_CACHE: TTLCache = TTLCache(maxsize=256, ttl=120)


def _num(value) -> float | None:
    """yfinance returns numpy scalars and occasional NaN. Normalise both."""
    try:
        if value is None:
            return None
        f = float(value)
        return None if f != f else f  # NaN
    except (TypeError, ValueError):
        return None


def _spark(ticker: str) -> list[dict]:
    """
    Today's shape at 5-minute resolution, falling back to 5 days of daily
    closes when the market is shut and there is no intraday data.
    """
    with _LOCK:
        hit = _SPARK_CACHE.get(ticker)
    if hit is not None:
        return hit

    out: list[dict] = []
    try:
        t = yf.Ticker(ticker)
        df = t.history(period="1d", interval="5m")
        if df is None or df.empty:
            df = t.history(period="5d", interval="1d")
        if df is not None and not df.empty and "Close" in df.columns:
            df = df[["Close"]].dropna()
            out = [
                {"t": ts.isoformat(), "c": round(float(c), 4)}
                for ts, c in zip(df.index, df["Close"])
            ]
    except Exception:
        out = []

    with _LOCK:
        _SPARK_CACHE[ticker] = out
    return out


def get_quote(ticker: str, with_series: bool = True) -> dict:
    """
    Live quote for one ticker.

    `ok` is False when Yahoo has nothing — a delisted symbol, a bad
    ticker, or a rate limit. The caller shows that state rather than a
    zero, because "$0.00" and "no data" mean very different things when
    you are looking at a position.
    """
    ticker = ticker.strip().upper()

    with _LOCK:
        cached = _QUOTE_CACHE.get(ticker)
    if cached is not None:
        quote = dict(cached)
    else:
        quote = {"ticker": ticker, "ok": False}
        try:
            fi = yf.Ticker(ticker).fast_info
            last = _num(getattr(fi, "last_price", None))
            # regular_market_previous_close is the true prior session;
            # previous_close can be the last bar in extended hours, which
            # makes the day's change read as ~0.
            prev = _num(getattr(fi, "regular_market_previous_close", None)) or _num(
                getattr(fi, "previous_close", None)
            )
            if last:
                change = (last - prev) if prev else None
                quote = {
                    "ticker": ticker,
                    "ok": True,
                    "price": last,
                    "previous_close": prev,
                    "change": round(change, 4) if change is not None else None,
                    "change_pct": (
                        round(change / prev * 100, 2) if change is not None and prev else None
                    ),
                    "open": _num(getattr(fi, "open", None)),
                    "day_high": _num(getattr(fi, "day_high", None)),
                    "day_low": _num(getattr(fi, "day_low", None)),
                    "year_high": _num(getattr(fi, "year_high", None)),
                    "year_low": _num(getattr(fi, "year_low", None)),
                    "year_change_pct": (
                        round(_num(getattr(fi, "year_change", None)) * 100, 2)
                        if _num(getattr(fi, "year_change", None)) is not None
                        else None
                    ),
                    "fifty_day_average": _num(getattr(fi, "fifty_day_average", None)),
                    "two_hundred_day_average": _num(
                        getattr(fi, "two_hundred_day_average", None)
                    ),
                    "volume": _num(getattr(fi, "last_volume", None)),
                    "avg_volume_10d": _num(getattr(fi, "ten_day_average_volume", None)),
                    "market_cap": _num(getattr(fi, "market_cap", None)),
                    "currency": getattr(fi, "currency", "USD") or "USD",
                    "exchange": getattr(fi, "exchange", "") or "",
                }
        except Exception:
            pass

        with _LOCK:
            _QUOTE_CACHE[ticker] = dict(quote)

    quote["fetched_at"] = datetime.now(timezone.utc).isoformat()
    if with_series and quote.get("ok"):
        quote["series"] = _spark(ticker)
    else:
        quote.setdefault("series", [])
    return quote
