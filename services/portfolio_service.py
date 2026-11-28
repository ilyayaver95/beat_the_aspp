"""
services/portfolio_service.py
=============================
The portfolio snapshot — baseline positions + forward trades + transfers
rolled through live prices into positions and summary totals.

Extracted from pages/1_Portfolio.py so the Streamlit page and the Vercel
Python API share one implementation. Keep this module free of streamlit
imports: it runs inside a serverless function where there is no session.

The only thing that had to change in the move was the price cache. The
page used @st.cache_data(ttl=30), which needs a Streamlit runtime; this
uses a plain TTLCache with the same 30-second window.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import yfinance as yf
from cachetools import TTLCache

from portfolio_baseline_db import (
    compute_combined_position,
    enrich_with_price,
    get_all_trades,
    get_meta,
    get_positions,
    get_trades_for_ticker,
    get_transfer_totals,
)

# 30s TTL matches the old @st.cache_data(ttl=30) on the Portfolio page.
# Shared across users on purpose — a quote is not user-specific, and on
# Vercel this also means one warm function serves every device.
_PRICE_CACHE: TTLCache = TTLCache(maxsize=512, ttl=30)
_PRICE_LOCK = threading.Lock()

# Last-known price per ticker, never expiring. Only consulted when the
# caller opts in with stale_ok — the favourites grid would rather show a
# minute-old quote instantly than block its first paint on Yahoo.
#
# Backed by a tiny table as well as this dict: on Vercel each Fluid
# instance starts with empty memory, so a dict-only layer meant every
# fresh instance still paid ~23 Yahoo round trips (~2.6s measured) on
# its first grid open. The table makes any instance's refresh serve all
# of them, in one SELECT.
_LAST_KNOWN: dict[str, float] = {}
_REFRESHING = threading.Event()
_PCACHE_READY = False
_PCACHE_LOCK = threading.Lock()

# Quotes older than this are not worth showing even as placeholders.
_DB_STALE_LIMIT_S = 15 * 60

# Symbols the user writes one way and Yahoo spells another. BTCUSD was
# failing EVERY quote fetch — and because failures are deliberately not
# cached, that one symbol re-paid a ~1.5s dead Yahoo lookup on every
# grid request.
_YAHOO_ALIASES = {
    "BTCUSD": "BTC-USD",
    "ETHUSD": "ETH-USD",
    "SOLUSD": "SOL-USD",
}

# Failures ARE remembered briefly on the stale_ok path, so a symbol
# Yahoo genuinely does not know cannot tax every grid open. 60s keeps
# the strict money path's retry-next-call semantics intact — snapshot
# never consults this.
_FAILED: TTLCache = TTLCache(maxsize=256, ttl=60)


def _ensure_price_cache() -> None:
    global _PCACHE_READY
    if _PCACHE_READY:
        return
    with _PCACHE_LOCK:
        if _PCACHE_READY:
            return
        try:
            from sqlalchemy import text as _text
            from db import get_engine
            with get_engine().begin() as conn:
                conn.execute(_text(
                    "CREATE TABLE IF NOT EXISTS price_cache ("
                    "  ticker VARCHAR(16) PRIMARY KEY,"
                    "  price DOUBLE PRECISION NOT NULL,"
                    "  fetched_at TIMESTAMP NOT NULL)"
                ))
        except Exception:
            pass  # cache is an optimisation; its absence must not break quotes
        _PCACHE_READY = True


def _db_last_known(tickers: list[str]) -> dict[str, float]:
    """Recent-enough cached prices for these tickers, one query."""
    _ensure_price_cache()
    try:
        from sqlalchemy import bindparam, text as _text
        from db import get_engine
        from datetime import datetime, timedelta, timezone
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            seconds=_DB_STALE_LIMIT_S
        )
        with get_engine().begin() as conn:
            rows = conn.execute(
                _text("SELECT ticker, price, fetched_at FROM price_cache "
                      "WHERE ticker IN :ts")
                .bindparams(bindparam("ts", expanding=True)),
                {"ts": tickers},
            ).all()
        return {t: float(pr) for t, pr, at in rows if at and at >= cutoff}
    except Exception:
        return {}


def _db_store_prices(prices: dict[str, float]) -> None:
    _ensure_price_cache()
    try:
        from sqlalchemy import text as _text
        from db import get_engine
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        params = [{"t": t, "p": v, "at": now} for t, v in prices.items() if v]
        if not params:
            return
        with get_engine().begin() as conn:
            # executemany: one round trip for the whole batch, not one
            # per ticker.
            conn.execute(_text(
                "INSERT INTO price_cache (ticker, price, fetched_at) "
                "VALUES (:t, :p, :at) "
                "ON CONFLICT (ticker) DO UPDATE SET "
                "  price = EXCLUDED.price, fetched_at = EXCLUDED.fetched_at"
            ), params)
    except Exception:
        pass


def fetch_prices(tickers: tuple[str, ...], stale_ok: bool = False) -> dict[str, float]:
    """
    Last price per ticker, 0.0 when unavailable.

    A failed lookup yields 0.0 rather than raising, matching the original
    behaviour: one dead ticker must not blank out the whole dashboard.
    Note that 0.0 is not cached, so a transient Yahoo failure is retried
    on the next call instead of being pinned for the full TTL.

    stale_ok=True is stale-while-revalidate: tickers whose 30s cache has
    expired are answered from the last known price immediately and
    refreshed in a background thread. The portfolio snapshot does NOT use
    it — money totals stay no more than 30s old — but the favourites
    grid does, because its job is a fast overview, not a mark-to-market.
    """
    prices: dict[str, float] = {}
    missing: list[str] = []

    with _PRICE_LOCK:
        for tkr in tickers:
            cached = _PRICE_CACHE.get(tkr)
            if cached is not None:
                prices[tkr] = cached
            else:
                missing.append(tkr)

    if stale_ok and missing:
        # Known-dead symbols are answered 0.0 without touching Yahoo.
        dead = [t for t in missing if t in _FAILED]
        for t in dead:
            prices[t] = 0.0
        missing = [t for t in missing if t not in _FAILED]
        if not missing:
            return prices
        # Memory first, then the shared table — one query answers every
        # ticker a previous instance has ever priced recently.
        unknown = [t for t in missing if t not in _LAST_KNOWN]
        if unknown:
            _LAST_KNOWN.update(_db_last_known(unknown))
        known = [t for t in missing if t in _LAST_KNOWN]
        if known:
            for t in known:
                prices[t] = _LAST_KNOWN[t]
            still_missing = [t for t in missing if t not in _LAST_KNOWN]
            # One background refresh at a time; a burst of grid opens
            # must not spawn a thread each.
            if not _REFRESHING.is_set():
                _REFRESHING.set()
                stale = list(missing)

                def _refresh() -> None:
                    try:
                        fetch_prices(tuple(stale))
                    finally:
                        _REFRESHING.clear()

                threading.Thread(target=_refresh, daemon=True).start()
            missing = still_missing
            if not missing:
                return prices

    if not missing:
        return prices

    def _one(tkr: str) -> tuple[str, float]:
        try:
            info = yf.Ticker(_YAHOO_ALIASES.get(tkr, tkr)).fast_info
            price = (getattr(info, "last_price", None)
                     or getattr(info, "previous_close", None))
            return tkr, (float(price) if price else 0.0)
        except Exception:
            return tkr, 0.0

    # These are network round trips, not computation, so they overlap.
    # Fetched one at a time, a 17-holding portfolio spent ~7.7s waiting —
    # on every page load the 30s cache had expired.
    #
    # Capped at 8: Yahoo rate-limits, and one portfolio should not open a
    # connection per holding.
    if len(missing) == 1:
        results = [_one(missing[0])]
    else:
        with ThreadPoolExecutor(max_workers=min(8, len(missing))) as pool:
            results = list(pool.map(_one, missing))

    for tkr, value in results:
        prices[tkr] = value
        if not value:
            _FAILED[tkr] = True
        if value:
            with _PRICE_LOCK:
                _PRICE_CACHE[tkr] = value
                _LAST_KNOWN[tkr] = value

    # Share what was fetched with every other instance.
    fresh = {t: v for t, v in results if v}
    if fresh:
        _db_store_prices(fresh)

    return prices


def clear_price_cache() -> None:
    """
    Drop every cached quote so the next fetch hits Yahoo.

    Replaces `_fetch_prices.clear()` from the @st.cache_data era. The
    Streamlit page calls this right after a write (a trade added, a
    baseline saved) so the dashboard reflects the change immediately
    instead of waiting out the TTL.
    """
    with _PRICE_LOCK:
        _PRICE_CACHE.clear()


def build_snapshot(user_id: int) -> tuple[list[dict], dict, dict]:
    """
    Return (positions, summary, meta) for one user.

    positions — one dict per ticker held in the baseline or traded since,
                enriched with the current price.
    summary   — portfolio totals: value, invested, gain, return %, cash.
    meta      — the user's baseline row (free_cash, as_of_date).
    """
    # Four independent reads, each a ~630ms round trip to a remote
    # database. Run sequentially that is 2.5s of pure waiting before any
    # work starts; they do not depend on each other, so overlap them.
    # SQLAlchemy hands each thread its own pooled connection.
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_meta      = pool.submit(get_meta, user_id)
        f_transfers = pool.submit(get_transfer_totals, user_id)
        f_positions = pool.submit(get_positions, user_id)
        f_trades    = pool.submit(get_all_trades, user_id)
        meta       = f_meta.result()
        transfers  = f_transfers.result()
        positions_rows = f_positions.result()
        all_trades = f_trades.result()

    baseline = {p["ticker"]: p for p in positions_rows}

    # Group the trades we already fetched instead of re-querying per
    # ticker below. get_all_trades returns them newest-first; the position
    # maths walks them chronologically, so each group is re-sorted ascending
    # by (date, id) — the exact ORDER BY get_trades_for_ticker used.
    trades_by_ticker: dict[str, list[dict]] = {}
    for tr in all_trades:
        trades_by_ticker.setdefault(tr["ticker"], []).append(tr)
    for group in trades_by_ticker.values():
        group.sort(key=lambda r: (r["trade_date"], r["id"]))

    all_tickers = sorted(set(baseline.keys()) | set(trades_by_ticker))

    baseline_cost_basis = sum(
        b["quantity"] * b["avg_cost_per_share"] for b in baseline.values()
    )
    total_invested = round(
        baseline_cost_basis + meta["free_cash"] + transfers["net"], 2
    )

    if not all_tickers:
        free_cash_now = meta["free_cash"] + transfers["net"]
        total_value = free_cash_now
        total_gain = total_value - total_invested
        return [], {
            "total_value":     round(total_value, 2),
            "total_invested":  total_invested,
            "total_gain":      round(total_gain, 2),
            "total_return_pct": round(
                (total_gain / total_invested * 100) if total_invested > 0 else 0.0, 2
            ),
            "total_cost":      0.0,
            "total_unreal":    0.0,
            "total_real":      0.0,
            "total_pnl":       0.0,
            "free_cash":       round(free_cash_now, 2),
            "open_positions":  0,
            "transfers_in":    transfers["total_in"],
            "transfers_out":   transfers["total_out"],
        }, meta

    # Live prices are post-split; stored trades are at the prices paid.
    # Restate every pre-split trade (and a baseline holding dated before
    # a split) in today's shares, or a split reads as a crash. Cost and
    # cash are unchanged by the restatement; only per-share figures move.
    from services import splits as _sp

    # Fetched alongside the prices — both are network-bound and
    # independent, so the slower one sets the wait, not their sum.
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_splits = pool.submit(
            _sp.fetch_many, [_YAHOO_ALIASES.get(t, t) for t in all_tickers]
        )
        prices = fetch_prices(tuple(all_tickers))
        split_map = f_splits.result()
    baseline_date = _sp._parse_date(meta.get("as_of_date"))

    positions = []
    total_value  = 0.0
    total_cost   = 0.0
    total_unreal = 0.0
    total_real   = 0.0

    for tkr in all_tickers:
        b = baseline.get(tkr)
        b_qty = b["quantity"]           if b else 0.0
        b_avg = b["avg_cost_per_share"] if b else 0.0
        # Was get_trades_for_ticker(user_id, tkr) — one round trip per
        # holding. With 17 positions that was 17 extra queries, ~10.7s of
        # pure latency, for rows get_all_trades had already returned.
        trades = trades_by_ticker.get(tkr, [])

        sp = split_map.get(_YAHOO_ALIASES.get(tkr, tkr).upper(), [])
        adj_trades = _sp.adjust_trades(trades, sp)
        bf = _sp.split_factor(baseline_date, sp) if (b and baseline_date) else 1.0
        adj_b_qty, adj_b_avg = b_qty * bf, (b_avg / bf if bf else b_avg)

        pos = compute_combined_position(adj_b_qty, adj_b_avg, adj_trades)
        pos["ticker"] = tkr
        pos["baseline_qty"]      = round(adj_b_qty, 6)
        pos["baseline_avg_cost"] = round(adj_b_avg, 4)

        # Splits that happened while this was held, plus the position as
        # entered (pre-split shares) — so the UI can show both, and the
        # numbers can be checked against a broker statement either way.
        held_from = min(
            [d for d in ([baseline_date] if b and b_qty > 0 else [])
             + [_sp._parse_date(t.get("trade_date")) for t in trades] if d],
            default=None,
        )
        pos["splits"] = _sp.splits_since(held_from, sp)
        if pos["splits"]:
            raw = compute_combined_position(b_qty, b_avg, trades)
            pos["as_entered"] = {
                "qty": raw["current_qty"],
                "avg_cost": raw["avg_cost_basis"],
            }
        pos = enrich_with_price(pos, prices.get(tkr, 0.0))
        positions.append(pos)

        if pos["current_qty"] > 0:
            total_value  += pos["current_value"]
            total_cost   += pos["cost_of_open_position"]
            total_unreal += pos["unrealized_pnl"]
        total_real += pos["realized_pnl"]

    free_cash_now = (
        meta["free_cash"]
        + transfers["net"]
        + sum(p["cash_flow"] for p in positions)
    )
    total_value += free_cash_now

    total_gain       = total_value - total_invested
    total_return_pct = (total_gain / total_invested * 100) if total_invested > 0 else 0.0

    invested_base = total_cost
    total_pnl     = total_unreal + total_real

    summary = {
        "total_value":      round(total_value, 2),
        "total_invested":   total_invested,
        "total_gain":       round(total_gain, 2),
        "total_return_pct": round(total_return_pct, 2),
        "total_cost":       round(invested_base, 2),
        "total_unreal":     round(total_unreal, 2),
        "total_real":       round(total_real, 2),
        "total_pnl":        round(total_pnl, 2),
        "free_cash":        round(free_cash_now, 2),
        "open_positions":   sum(1 for p in positions if p["current_qty"] > 0),
        "transfers_in":     transfers["total_in"],
        "transfers_out":    transfers["total_out"],
    }
    return positions, summary, meta
