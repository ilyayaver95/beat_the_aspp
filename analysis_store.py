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
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Column, DateTime, Index, String, Table, Text, text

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
    # report_html was added after the table shipped, and create_all never
    # alters an existing table.
    try:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE analyses ADD COLUMN report_html TEXT"))
    except Exception:
        pass  # already there


def _ensure_table() -> None:
    """
    Create the table on first use.

    save_analysis is called deep inside orchestrator.run_analysis, which
    has no setup step of its own, so the table has to be guaranteed here
    rather than by a caller remembering to do it.
    """
    try:
        init_db()
    except Exception:
        pass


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
