"""
services/splits.py
==================
Stock splits, and restating trades in today's share terms.

Yahoo back-adjusts every price for splits, but a trade is stored at the
price actually paid. Comparing the two raw — a pre-split fill against a
post-split quote — makes an 8-for-1 split look like an 87% loss. So
trades are restated AT READ TIME: what was entered stays in the database
untouched, and every calculation sees post-split shares. A trade dated on
or after the ex-date is never adjusted, so post-split entries cannot be
counted twice.

Price is divided and quantity multiplied by the same factor, so cost,
proceeds, cash flow and realized P/L are unchanged by construction —
only per-share numbers move.

Splits are cached three ways, because the Portfolio page needs them for
every holding on every load:
  memory   per instance, 12h
  database one row per ticker, shared by every instance, refreshed after 12h
  Yahoo    only for a ticker never seen or gone stale
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import yfinance as yf
from cachetools import TTLCache

_TTL = timedelta(hours=12)
_MEM: TTLCache = TTLCache(maxsize=512, ttl=_TTL.total_seconds())
# A failed Yahoo lookup is retried after 10 minutes, not on every load.
_FAILED: TTLCache = TTLCache(maxsize=256, ttl=600)
_LOCK = threading.Lock()
_TABLE_READY = False

Splits = list[tuple[date, float]]


def _parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


# ── Storage ───────────────────────────────────────────────────────


def _ensure_table() -> None:
    global _TABLE_READY
    if _TABLE_READY:
        return
    from sqlalchemy import text
    from db import get_engine

    with get_engine().begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS ticker_splits ("
            "  ticker VARCHAR(32) PRIMARY KEY,"
            "  splits TEXT NOT NULL,"
            "  fetched_at VARCHAR(40) NOT NULL)"
        ))
    _TABLE_READY = True


def _db_read(symbols: list[str]) -> dict[str, tuple[Splits, datetime]]:
    try:
        from sqlalchemy import bindparam, text
        from db import get_engine

        # No CREATE TABLE here: it is a whole extra round trip on every
        # cold read. A missing table just fails into the except, and the
        # first write creates it.
        with get_engine().begin() as conn:
            rows = conn.execute(
                text("SELECT ticker, splits, fetched_at FROM ticker_splits "
                     "WHERE ticker IN :t").bindparams(bindparam("t", expanding=True)),
                {"t": symbols},
            ).all()
        return {
            r[0]: (
                [(date.fromisoformat(d), float(x)) for d, x in json.loads(r[1])],
                datetime.fromisoformat(r[2]),
            )
            for r in rows
        }
    except Exception:
        return {}


def _db_write(found: dict[str, Splits]) -> None:
    if not found:
        return
    try:
        from sqlalchemy import text
        from db import get_engine

        _ensure_table()
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with get_engine().begin() as conn:
            for sym, sp in found.items():
                payload = json.dumps([(d.isoformat(), r) for d, r in sp])
                # Delete + insert works the same on SQLite and Postgres.
                conn.execute(text("DELETE FROM ticker_splits WHERE ticker = :t"),
                             {"t": sym})
                conn.execute(text(
                    "INSERT INTO ticker_splits (ticker, splits, fetched_at) "
                    "VALUES (:t, :s, :f)"), {"t": sym, "s": payload, "f": now})
    except Exception:
        pass  # losing the cache row only costs a re-fetch next time


def _from_yahoo(symbol: str) -> Splits | None:
    """None on failure — distinct from [] (Yahoo answered: no splits)."""
    try:
        s = yf.Ticker(symbol).splits
        return sorted(
            (ts.date(), float(r))
            for ts, r in zip(s.index, s.values)
            if float(r) > 0 and float(r) != 1.0
        )
    except Exception:
        return None


def fetch_many(symbols: list[str]) -> dict[str, Splits]:
    """
    Splits for several Yahoo symbols at once.

    A symbol Yahoo could not be asked about is left out of the result —
    callers then leave its trades as entered, and see that it was not
    checked rather than being told "no splits".
    """
    symbols = sorted({s.upper() for s in symbols if s})
    out: dict[str, Splits] = {}
    with _LOCK:
        for s in symbols:
            hit = _MEM.get(s)
            if hit is not None:
                out[s] = hit
    missing = [s for s in symbols if s not in out]
    if not missing:
        return out

    now = datetime.now(timezone.utc)
    stored = _db_read(missing)
    stale: dict[str, Splits] = {}
    to_fetch = []
    for s in missing:
        if s in stored and now - stored[s][1] < _TTL:
            out[s] = stored[s][0]
        else:
            if s in stored:
                stale[s] = stored[s][0]
            if s not in _FAILED:
                to_fetch.append(s)

    fresh: dict[str, Splits] = {}
    if to_fetch:
        with ThreadPoolExecutor(max_workers=min(8, len(to_fetch))) as pool:
            for s, sp in zip(to_fetch, pool.map(_from_yahoo, to_fetch)):
                if sp is None:
                    _FAILED[s] = True
                else:
                    fresh[s] = sp
        _db_write(fresh)
    out.update(fresh)
    # Yahoo unreachable but we have an older answer: splits do not
    # un-happen, so a stale list is far better than none.
    for s, sp in stale.items():
        out.setdefault(s, sp)

    # Remember everything that came back current — from Yahoo or from a
    # fresh database row — but not a stale fallback, so that one is
    # retried once the failure cache lets go.
    with _LOCK:
        for s, sp in out.items():
            if s not in stale or s in fresh:
                _MEM[s] = sp
    return out


def fetch_splits(symbol: str) -> Splits:
    """Splits for one symbol; [] when none or when Yahoo could not be asked."""
    return fetch_many([symbol]).get(symbol.upper(), [])


# ── Restating trades ──────────────────────────────────────────────


def split_factor(when: date, splits: Splits) -> float:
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


def split_label(ratio: float) -> str:
    """'4:1' for a forward split, '1:10' for a reverse one."""
    if ratio >= 1:
        return f"{ratio:g}:1"
    return f"1:{1 / ratio:g}"


def adjust_trades(trades: list[dict], splits: Splits) -> list[dict]:
    """
    Copies of `trades` in today's share terms.

    Each adjusted copy keeps what was entered under orig_quantity /
    orig_price, and its factor under split_factor.
    """
    if not splits:
        return list(trades)
    out = []
    for t in trades:
        when = _parse_date(t.get("trade_date"))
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


def splits_since(first: date | None, splits: Splits) -> list[dict]:
    """The splits that happened while a position was held, for display."""
    if first is None:
        return []
    return [
        {"d": d.isoformat(), "ratio": r, "label": split_label(r)}
        for d, r in splits
        if d > first
    ]
