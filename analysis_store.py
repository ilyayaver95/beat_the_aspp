"""
analysis_store.py
=================
Persistence layer for analysis results.

Saves and loads structured analysis data (TechnicalReport + FinalReport)
so the scanner can read support levels and buy zones later.

Storage: the `analyses` table on the shared database (Postgres in the
cloud, SQLite locally). It used to be data/analyses/{TICKER}_latest.json,
which cannot work in a Vercel function — the filesystem is read-only.

Rows are keyed by ticker ALONE, not by user. That preserves the previous
behaviour and is deliberate: an analysis of AAPL is derived from public
market data and is identical whoever asked for it, so sharing the row
means one LLM run serves everyone instead of one per account. Favorites
and portfolios remain user-scoped; only this cache is shared.

The public functions keep their original signatures so scanner.py,
orchestrator.py and the Streamlit app need no changes.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (Column, DateTime, Index, String, Table, Text,
                        bindparam, text)

from db import get_engine, metadata
from models.report import (
    TechnicalReport, FundamentalReport, SentimentReport, FinalReport,
)

analyses = Table(
    "analyses", metadata,
    Column("ticker", String(16), primary_key=True),
    Column("analysis_date", String(19), nullable=False),  # "YYYY-MM-DD HH:MM:SS"
    Column("payload", Text, nullable=False),              # the full JSON blob
    # The rendered report from report_generator.build_html_report. Stored
    # so the web app serves the SAME markup the local run produces,
    # rather than a second implementation that drifts from it.
    Column("report_html", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Index("idx_analyses_updated", "updated_at"),
)


def init_db() -> None:
    eng = get_engine()
    metadata.create_all(eng, tables=[analyses])
    # Every run is also appended to analysis_history, so an old verdict
    # can be reread instead of being overwritten by the next run. The
    # `analyses` row stays the "latest" pointer everything else reads.
    try:
        with eng.begin() as conn:
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS analysis_history ("
                "  id SERIAL PRIMARY KEY,"
                "  ticker VARCHAR(16) NOT NULL,"
                "  analysis_date VARCHAR(19) NOT NULL,"
                "  payload TEXT NOT NULL,"
                "  report_html TEXT,"
                "  created_at TIMESTAMPTZ NOT NULL)"
            ) if eng.dialect.name == "postgresql" else text(
                "CREATE TABLE IF NOT EXISTS analysis_history ("
                "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
                "  ticker VARCHAR(16) NOT NULL,"
                "  analysis_date VARCHAR(19) NOT NULL,"
                "  payload TEXT NOT NULL,"
                "  report_html TEXT,"
                "  created_at TIMESTAMP NOT NULL)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_hist_ticker "
                "ON analysis_history (ticker, created_at DESC)"
            ))
    except Exception:
        pass
    # report_html was added after the table shipped, and create_all never
    # alters an existing table.
    try:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE analyses ADD COLUMN report_html TEXT"))
    except Exception:
        pass  # already there


# init_db() issues CREATE TABLE / CREATE INDEX / ALTER TABLE. Against a
# remote Postgres that measured 2.1 SECONDS, and _ensure_table sits at the
# top of all seven public functions — so rendering a 23-card grid spent
# ~48s re-declaring a schema that already existed. The schema cannot
# change while the process runs, so do it once.
_SCHEMA_READY = False
_SCHEMA_LOCK = threading.Lock()


def _ensure_table() -> None:
    """
    Create the table on first use, once per process.

    save_analysis is called deep inside orchestrator.run_analysis, which
    has no setup step of its own, so the table has to be guaranteed here
    rather than by a caller remembering to do it.
    """
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _SCHEMA_LOCK:
        if _SCHEMA_READY:      # another thread won the race while we waited
            return
        try:
            init_db()
        except Exception:
            pass
        # Set even on failure: a broken connection re-raises on the real
        # query a moment later with a far clearer error than repeated DDL,
        # and retrying 2s of DDL on every call helps nothing.
        _SCHEMA_READY = True


def save_analysis(
    ticker: str,
    tech_report: TechnicalReport,
    fund_report: FundamentalReport,
    sent_report: SentimentReport,
    final_report: FinalReport,
    report_html: str | None = None,
) -> str:
    """
    Save all agent reports as one row for later scanning.

    Returns a short identifier for logging. The original returned a file
    path; nothing parses it, only prints it.
    """
    _ensure_table()
    ticker = ticker.strip().upper()
    now = datetime.now(timezone.utc)

    data = {
        "ticker": ticker,
        "analysis_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "technical": tech_report.model_dump(mode="json"),
        "fundamental": fund_report.model_dump(mode="json"),
        "sentiment": sent_report.model_dump(mode="json"),
        "final": final_report.model_dump(mode="json"),
    }
    payload = json.dumps(data, default=str)

    eng = get_engine()
    sql = (
        "INSERT INTO analyses (ticker, analysis_date, payload, report_html, updated_at) "
        "VALUES (:t, :d, :p, :h, :now) "
        "ON CONFLICT (ticker) DO UPDATE SET "
        "  analysis_date = EXCLUDED.analysis_date, "
        "  payload = EXCLUDED.payload, "
        "  report_html = EXCLUDED.report_html, "
        "  updated_at = EXCLUDED.updated_at"
    )
    with eng.begin() as conn:
        conn.execute(text(sql), {
            "t": ticker, "d": data["analysis_date"], "p": payload,
            "h": report_html, "now": now,
        })
        # Append to the history alongside the latest-row upsert, in the
        # same transaction so the two can never disagree.
        conn.execute(text(
            "INSERT INTO analysis_history "
            "(ticker, analysis_date, payload, report_html, created_at) "
            "VALUES (:t, :d, :p, :h, :now)"
        ), {
            "t": ticker, "d": data["analysis_date"], "p": payload,
            "h": report_html, "now": now,
        })

    return f"analyses:{ticker}"


def load_analysis(ticker: str) -> Optional[dict]:
    """
    Load the latest saved analysis for a ticker.

    Returns a dict with keys ticker, analysis_date, technical,
    fundamental, sentiment, final — or None if there is none.
    """
    _ensure_table()
    with get_engine().begin() as conn:
        row = conn.execute(
            text("SELECT payload FROM analyses WHERE ticker = :t"),
            {"t": ticker.strip().upper()},
        ).first()
    if row is None:
        return None
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return None


def load_analyses(tickers: list[str]) -> dict[str, dict]:
    """
    Full payloads for many tickers in ONE query, keyed by ticker.

    The favourites grid called load_analysis once per card. Every call is
    a separate round trip, and against a remote database the latency —
    not the work — is the cost: 23 cards meant 23 sequential round trips
    before the first card could be drawn.

    Missing tickers are simply absent from the result, so callers keep
    using `.get(ticker)` exactly as they did with load_analysis.
    """
    _ensure_table()
    wanted = [t.strip().upper() for t in tickers if t and t.strip()]
    if not wanted:
        return {}

    with get_engine().begin() as conn:
        rows = conn.execute(
            text("SELECT ticker, payload FROM analyses WHERE ticker IN :ts")
            .bindparams(bindparam("ts", expanding=True)),
            {"ts": wanted},
        ).all()

    out: dict[str, dict] = {}
    for ticker, payload in rows:
        try:
            out[ticker] = json.loads(payload)
        except (TypeError, ValueError):
            continue
    return out


def get_analysis_age_days(ticker: str) -> Optional[float]:
    """How many days old the latest analysis is, or None if there is none."""
    data = load_analysis(ticker)
    if not data or "analysis_date" not in data:
        return None
    try:
        analysis_dt = datetime.strptime(data["analysis_date"], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        analysis_dt = datetime.strptime(data["analysis_date"][:10], "%Y-%m-%d")
    return (datetime.now() - analysis_dt).total_seconds() / 86400


def list_all_analyses() -> list[dict]:
    """A summary row per saved analysis, newest first."""
    _ensure_table()
    with get_engine().begin() as conn:
        rows = conn.execute(
            text("SELECT payload FROM analyses ORDER BY updated_at DESC")
        ).all()

    results = []
    for (payload,) in rows:
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            continue
        results.append({
            "ticker": data.get("ticker", ""),
            "company_name": (data.get("final", {}).get("company_name")
                             or data.get("fundamental", {}).get("company_name")),
            "analysis_date": data.get("analysis_date", "Unknown"),
            "verdict": data.get("final", {}).get("verdict", "N/A"),
            "composite_score": data.get("final", {}).get("composite_score"),
            "support_levels": data.get("technical", {}).get("support_levels", []),
            "current_price": data.get("final", {}).get("current_price"),
        })
    return results


def load_report_html(ticker: str) -> Optional[str]:
    """The stored HTML report for a ticker, or None if there is none."""
    _ensure_table()
    with get_engine().begin() as conn:
        row = conn.execute(
            text("SELECT report_html FROM analyses WHERE ticker = :t"),
            {"t": ticker.strip().upper()},
        ).first()
    return row[0] if row and row[0] else None


# ── History ───────────────────────────────────────────────────────


def list_history(ticker: str) -> list[dict]:
    """Every stored run for a ticker, newest first."""
    _ensure_table()
    with get_engine().begin() as conn:
        rows = conn.execute(text(
            "SELECT id, analysis_date, payload, "
            "       CASE WHEN report_html IS NULL THEN 0 ELSE 1 END "
            "FROM analysis_history WHERE ticker = :t "
            "ORDER BY created_at DESC LIMIT 60"
        ), {"t": ticker.strip().upper()}).all()

    out = []
    for rid, when, payload, has_html in rows:
        try:
            final = json.loads(payload).get("final", {})
        except (TypeError, ValueError):
            final = {}
        out.append({
            "id": int(rid),
            "analysis_date": when,
            "verdict": final.get("verdict"),
            "composite_score": final.get("composite_score"),
            "current_price": final.get("current_price"),
            "has_report": bool(has_html),
        })
    return out


def load_history_entry(entry_id: int) -> Optional[dict]:
    """One historical run by id, with its report."""
    _ensure_table()
    with get_engine().begin() as conn:
        row = conn.execute(text(
            "SELECT payload, report_html FROM analysis_history WHERE id = :i"
        ), {"i": int(entry_id)}).first()
    if row is None:
        return None
    try:
        data = json.loads(row[0])
    except (TypeError, ValueError):
        return None
    data["report_html"] = row[1]
    return data
