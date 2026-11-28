"""
cost_tracker.py
===============
Tracks LLM API token usage and associated costs.

HOW IT WORKS:
  1. Agents call set_context(ticker, operation) at the start of each run.
     This stores the context in a thread-local variable so parallel agents
     don't overwrite each other's context.
  2. AnthropicLLMClient wraps its .messages with TrackedMessages.
  3. TrackedMessages intercepts parse() / stream() calls and records usage
     after each response is received from the Anthropic SDK.
  4. Records are appended to data/usage_log.jsonl (one JSON per line).
  5. app.py reads session / 24h / total stats from the tracker singleton.

PRICING (Claude API, USD per 1 million tokens, as of Nov 2026):
  claude-opus-5-5:     $4 input / $20 output / $5.00 cache-write / $0.20 cache-read
  claude-sonnet-5-5:   $2 input / $10 output / $2.50 cache-write / $0.10 cache-read
Cache writes are the 5-minute TTL (1.25x input). Older models stay in the
table so historical usage rows keep pricing correctly.
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

# ── Pricing table (USD per 1M tokens) ─────────────────────────────────────
_PRICING: dict[str, dict[str, float]] = {
    "claude-opus-5-5": {
        "input":        4.00,
        "output":      20.00,
        "cache_write":  5.00,
        "cache_read":   0.20,
    },
    "claude-sonnet-5-5": {
        "input":        2.00,
        "output":      10.00,
        "cache_write":  2.50,
        "cache_read":   0.10,
    },
    "claude-haiku-5-5": {
        "input":        0.10,
        "output":       0.50,
        "cache_write":  0.125,
        "cache_read":   0.01,
    },
    # Previous generation — kept so historical usage rows price correctly.
    # Opus 4.6 was listed here at $15/$75 (the Opus 4.1 rate), which
    # overstated every past Opus run about 3x; corrected to $5/$25.
    "claude-opus-4-6": {
        "input":        5.00,
        "output":      25.00,
        "cache_write":  6.25,
        "cache_read":   0.50,
    },
    "claude-sonnet-4-6": {
        "input":        3.00,
        "output":      15.00,
        "cache_write":  3.75,
        "cache_read":   0.30,
    },
    "claude-haiku-4-5-20251001": {
        "input":        1.00,
        "output":        5.00,
        "cache_write":   1.25,
        "cache_read":    0.10,
    },
}
_PRICING["claude-haiku-4-5"] = _PRICING["claude-haiku-4-5-20251001"]
# Fallback — assume Opus pricing for unknown models (conservative / safe)
_DEFAULT_RATES = _PRICING["claude-opus-5-5"]

# One ticker analysis = 3 agents + synthesis + JSON parse = 5 LLM calls.
CALLS_PER_ANALYSIS = 5

# Rough baseline used only when no historical data exists yet.
_DEFAULT_AVG_PER_ANALYSIS = {
    "input":       6000,
    "output":      3000,
    "cache_write": 1000,
    "cache_read":  2000,
}

USAGE_LOG_FILE = "data/usage_log.jsonl"

# ── Thread-local context ───────────────────────────────────────────────────
_ctx = threading.local()


def set_context(ticker: str, operation: str) -> None:
    """
    Tag subsequent API calls on this thread with the given ticker and operation.
    Call this at the start of each agent function before any LLM call.

    Example:
        set_context("AAPL", "technical_agent")
    """
    _ctx.ticker = ticker
    _ctx.operation = operation


def set_user(user_id: int | None) -> None:
    """
    Tag subsequent calls on this thread with the user who triggered them.

    Thread-local rather than global because a Vercel function serves
    several requests at once, and the three agents each run on their own
    worker thread — a module-level value would mix users' spend together.
    """
    _ctx.user_id = user_id


def _get_context() -> tuple[str, str]:
    return getattr(_ctx, "ticker", "unknown"), getattr(_ctx, "operation", "unknown")


def _get_user() -> int | None:
    return getattr(_ctx, "user_id", None)


# ── Cost calculation ───────────────────────────────────────────────────────

def compute_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> float:
    """Return the USD cost for one API call. Rounded to 6 decimal places."""
    rates = _PRICING.get(model, _DEFAULT_RATES)
    return round(
        input_tokens            * rates["input"]       / 1_000_000
        + output_tokens         * rates["output"]      / 1_000_000
        + cache_creation_tokens * rates["cache_write"] / 1_000_000
        + cache_read_tokens     * rates["cache_read"]  / 1_000_000,
        6,
    )


def list_priced_models() -> list[str]:
    """Return the models for which we know pricing — used by the predictor UI."""
    return list(_PRICING.keys())


def predict_analysis_cost(
    model: str,
    avg_input: int,
    avg_output: int,
    avg_cache_write: int = 0,
    avg_cache_read: int = 0,
) -> float:
    """
    Predict the USD cost of one full ticker analysis if every call used `model`.
    Token averages should already be aggregated across all 5 calls in the run.
    """
    return compute_cost(
        model, avg_input, avg_output, avg_cache_write, avg_cache_read
    )


def _avg_per_analysis(records: list[dict]) -> dict:
    """
    Estimate per-analysis token averages from past records.
    Counts distinct synthesis calls as the number of analyses (one per run).
    Falls back to len(records) / CALLS_PER_ANALYSIS if no synthesis tag found.
    """
    if not records:
        return {**_DEFAULT_AVG_PER_ANALYSIS, "cost": 0.0, "analyses": 0}

    num_analyses = sum(1 for r in records if r.get("op") == "synthesis")
    if num_analyses == 0:
        num_analyses = max(1, len(records) // CALLS_PER_ANALYSIS)

    return {
        "input":       sum(r.get("in", 0) for r in records) // num_analyses,
        "output":      sum(r.get("out", 0) for r in records) // num_analyses,
        "cache_write": sum(r.get("cw", 0) for r in records) // num_analyses,
        "cache_read":  sum(r.get("cr", 0) for r in records) // num_analyses,
        "cost":        round(sum(r.get("$", 0.0) for r in records) / num_analyses, 4),
        "analyses":    num_analyses,
    }


# ── UsageTracker ───────────────────────────────────────────────────────────

class UsageTracker:
    """
    Thread-safe singleton that records every Anthropic API call.

    Two layers of storage:
      - In-memory accumulators  → instant session stats (no disk I/O)
      - Persistent JSONL file   → 24h and all-time history across restarts
    """

    def __init__(self) -> None:
        self.session_id: str = str(uuid.uuid4())[:8]
        self._lock = threading.Lock()
        # Session accumulators (reset every time the Python process restarts)
        self._s_input: int = 0
        self._s_output: int = 0
        self._s_cache_write: int = 0
        self._s_cache_read: int = 0
        self._s_cost: float = 0.0
        self._s_calls: int = 0
        # Read-only filesystem in a serverless function. The usage log
        # is a local-dev convenience; losing it must never stop an
        # analysis from running.
        try:
            os.makedirs("data", exist_ok=True)
            self._can_write = True
        except OSError:
            self._can_write = False

    # ── Public: recording ──────────────────────────────────────────────

    def record(
        self,
        ticker: str,
        operation: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_creation_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> float:
        """
        Persist one API call record and update session accumulators.
        Returns the USD cost for that call.
        """
        cost = compute_cost(
            model, input_tokens, output_tokens, cache_creation_tokens, cache_read_tokens
        )
        entry = {
            "ts":  datetime.now(timezone.utc).isoformat(),
            "sid": self.session_id,
            "tkr": ticker,
            "op":  operation,
            "mdl": model,
            "in":  input_tokens,
            "out": output_tokens,
            "cw":  cache_creation_tokens,
            "cr":  cache_read_tokens,
            "$":   cost,
            "uid": _get_user(),
        }
        _db_record(entry)

        with self._lock:
            if getattr(self, "_can_write", True):
                try:
                    with open(USAGE_LOG_FILE, "a", encoding="utf-8") as f:
                        f.write(json.dumps(entry) + "\n")
                except OSError:
                    self._can_write = False
            self._s_input       += input_tokens
            self._s_output      += output_tokens
            self._s_cache_write += cache_creation_tokens
            self._s_cache_read  += cache_read_tokens
            self._s_cost        += cost
            self._s_calls       += 1
        return cost

    # ── Public: querying ───────────────────────────────────────────────

    def get_session_stats(self) -> dict:
        """Return in-memory stats for the current process session (fast, no I/O)."""
        with self._lock:
            return {
                "calls":       self._s_calls,
                "input":       self._s_input,
                "output":      self._s_output,
                "cache_write": self._s_cache_write,
                "cache_read":  self._s_cache_read,
                "total":       self._s_input + self._s_output + self._s_cache_write + self._s_cache_read,
                "cost":        round(self._s_cost, 4),
            }

    def get_24h_stats(self) -> dict:
        """Return aggregated stats for the past 24 hours (reads JSONL file)."""
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        return self._aggregate(self._load(since_ts=since))

    def get_total_stats(self) -> dict:
        """Return aggregated stats for all time (reads JSONL file)."""
        return self._aggregate(self._load())

    def get_per_analysis_estimate(self) -> dict:
        """
        Average token usage and cost per single ticker analysis.
        Prefers the last 24h of data, then falls back to all-time, then defaults.
        """
        h24 = self._load(
            since_ts=datetime.now(timezone.utc) - timedelta(hours=24)
        )
        if sum(1 for r in h24 if r.get("op") == "synthesis") >= 1:
            return _avg_per_analysis(h24)
        return _avg_per_analysis(self._load())

    # ── Private helpers ────────────────────────────────────────────────

    def _load(self, since_ts: Optional[datetime] = None) -> list[dict]:
        """
        Usage records, newest-inclusive, in the JSONL record shape.

        Reads the DATABASE first, so the Streamlit panel sees runs made
        from the deployed app too — the JSONL file only ever holds what
        this machine did, which made the local and web panels disagree.
        The file remains the fallback for a local run with no
        DATABASE_URL configured.
        """
        rows = _db_load(since_ts)
        if rows is not None:
            return rows

        if not os.path.exists(USAGE_LOG_FILE):
            return []
        records = []
        try:
            with open(USAGE_LOG_FILE, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                        if since_ts:
                            ts = datetime.fromisoformat(r["ts"])
                            if ts.tzinfo is None:
                                ts = ts.replace(tzinfo=timezone.utc)
                            if ts < since_ts:
                                continue
                        records.append(r)
                    except (json.JSONDecodeError, KeyError, ValueError):
                        continue
        except OSError:
            pass
        return records

    @staticmethod
    def _aggregate(records: list[dict]) -> dict:
        inp  = sum(r.get("in",  0) for r in records)
        out  = sum(r.get("out", 0) for r in records)
        cw   = sum(r.get("cw",  0) for r in records)
        cr   = sum(r.get("cr",  0) for r in records)
        cost = sum(r.get("$",   0.0) for r in records)
        return {
            "calls":       len(records),
            "input":       inp,
            "output":      out,
            "cache_write": cw,
            "cache_read":  cr,
            "total":       inp + out + cw + cr,
            "cost":        round(cost, 4),
        }


# ── Module-level singleton (shared across all imports) ─────────────────────
tracker = UsageTracker()


# ── TrackedMessages — wraps Anthropic messages interface ───────────────────

class _TrackedStream:
    """
    Wraps Anthropic's MessageStreamManager context manager.
    Captures token usage from get_final_message() on context exit.
    """

    def __init__(self, mgr, tracker_ref: UsageTracker, model: str) -> None:
        self._mgr = mgr
        self._tracker = tracker_ref
        self._model = model
        self._stream = None

    def __enter__(self):
        self._stream = self._mgr.__enter__()
        return self

    def __iter__(self):
        return iter(self._stream)

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Capture usage before tearing down the stream
        try:
            msg = self._stream.get_final_message()
            if msg and getattr(msg, "usage", None):
                u = msg.usage
                ticker, op = _get_context()
                self._tracker.record(
                    ticker=ticker,
                    operation=op,
                    model=self._model,
                    input_tokens=getattr(u, "input_tokens", 0) or 0,
                    output_tokens=getattr(u, "output_tokens", 0) or 0,
                    cache_creation_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
                    cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
                )
        except Exception:
            pass  # Never let tracking errors break the analysis
        return self._mgr.__exit__(exc_type, exc_val, exc_tb)

    def __getattr__(self, name):
        """Forward unknown attributes to the real MessageStream."""
        return getattr(self._stream, name)


class TrackedMessages:
    """
    Drop-in wrapper for anthropic.resources.Messages.
    Intercepts parse() and stream() to record token usage via the tracker.

    COST OPTIMIZATION — Automatic Prompt Caching:
      Any string `system=` prompt is automatically converted to a cacheable
      content block (cache_control: ephemeral). This is transparent to all agents.

      How caching saves money:
        First call:  system tokens billed at cache_write rate (+25% vs normal)
        Next calls (within 5 min): system tokens billed at cache_read rate (-90%)

      For repeated analyses (common in a trading session), this cuts system-prompt
      costs by ~90%. The actual $ saving depends on system prompt size (~200-400
      tokens per agent), but every bit counts on long sessions.

    Usage:
        client.messages = TrackedMessages(client.messages, tracker)
    """

    def __init__(self, real_messages, tracker_ref: UsageTracker) -> None:
        self._real = real_messages
        self._tracker = tracker_ref

    @staticmethod
    def _inject_cache_control(kwargs: dict) -> dict:
        """
        Convert a plain string system prompt to a cacheable content block.
        Leaves list-style system prompts (already formatted) unchanged.
        """
        system = kwargs.get("system")
        if isinstance(system, str) and system:
            kwargs = dict(kwargs)  # shallow copy — don't mutate caller's dict
            kwargs["system"] = [{
                "type": "text",
                "text": system,
                "cache_control": {"type": "ephemeral"},
            }]
        return kwargs

    def parse(self, model: str = "claude-opus-5-5", **kwargs):
        kwargs = self._inject_cache_control(kwargs)
        result = self._real.parse(model=model, **kwargs)
        try:
            usage = getattr(result, "usage", None)
            if usage:
                ticker, op = _get_context()
                self._tracker.record(
                    ticker=ticker,
                    operation=op,
                    model=model,
                    input_tokens=getattr(usage, "input_tokens", 0) or 0,
                    output_tokens=getattr(usage, "output_tokens", 0) or 0,
                    cache_creation_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
                    cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
                )
        except Exception:
            pass
        return result

    def stream(self, model: str = "claude-opus-5-5", **kwargs):
        kwargs = self._inject_cache_control(kwargs)
        mgr = self._real.stream(model=model, **kwargs)
        return _TrackedStream(mgr, self._tracker, model)

    def __getattr__(self, name):
        """Forward .create() and any other methods to the real messages object."""
        return getattr(self._real, name)


# ── Database-backed usage log ─────────────────────────────────────────────
#
# The JSONL file above is a local-dev convenience and is lost on Vercel,
# where the filesystem is read-only and every invocation is fresh. These
# helpers mirror each record into Postgres so the cost panel works in the
# deployed app too. Failures here never interrupt an analysis: losing an
# accounting row must not cost the user their run.

def _db_record(entry: dict) -> None:
    try:
        from sqlalchemy import text as _t
        from db import get_engine

        eng = get_engine()
        with eng.begin() as conn:
            conn.execute(_t(
                "CREATE TABLE IF NOT EXISTS usage_log ("
                "  id SERIAL PRIMARY KEY,"
                "  user_id INTEGER,"
                "  ts TIMESTAMPTZ NOT NULL,"
                "  ticker VARCHAR(16),"
                "  operation VARCHAR(64),"
                "  model VARCHAR(96),"
                "  input_tokens INTEGER, output_tokens INTEGER,"
                "  cache_write INTEGER, cache_read INTEGER,"
                "  cost DOUBLE PRECISION)"
            ) if eng.dialect.name == "postgresql" else _t(
                "CREATE TABLE IF NOT EXISTS usage_log ("
                "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
                "  user_id INTEGER,"
                "  ts TIMESTAMP NOT NULL,"
                "  ticker VARCHAR(16),"
                "  operation VARCHAR(64),"
                "  model VARCHAR(96),"
                "  input_tokens INTEGER, output_tokens INTEGER,"
                "  cache_write INTEGER, cache_read INTEGER,"
                "  cost DOUBLE PRECISION)"
            ))
            conn.execute(_t(
                "INSERT INTO usage_log "
                "(user_id, ts, ticker, operation, model, input_tokens,"
                " output_tokens, cache_write, cache_read, cost) "
                "VALUES (:u,:ts,:tk,:op,:m,:i,:o,:cw,:cr,:c)"
            ), {
                "u": entry.get("uid"),
                "ts": datetime.fromisoformat(entry["ts"]),
                "tk": entry.get("tkr"), "op": entry.get("op"),
                "m": entry.get("mdl"), "i": entry.get("in"),
                "o": entry.get("out"), "cw": entry.get("cw"),
                "cr": entry.get("cr"), "c": entry.get("$"),
            })
    except Exception:
        pass


def db_stats(user_id: int | None = None) -> dict:
    """
    Spend and token totals from the database.

    Returns {"day": {...}, "month": {...}, "total": {...}, "by_model": [...]}
    scoped to one user, or across everyone when user_id is None.
    """
    from sqlalchemy import text as _t
    from db import get_engine

    def _row(where: str, params: dict) -> dict:
        sql = (
            "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0),"
            "       COALESCE(SUM(cache_write),0), COALESCE(SUM(cache_read),0),"
            "       COALESCE(SUM(cost),0), COUNT(*) FROM usage_log " + where
        )
        with get_engine().begin() as conn:
            r = conn.execute(_t(sql), params).first()
        return {
            "input": int(r[0]), "output": int(r[1]),
            "cache_write": int(r[2]), "cache_read": int(r[3]),
            "cost": float(r[4]), "calls": int(r[5]),
        }

    try:
        now = datetime.now(timezone.utc)
        scope = "WHERE user_id = :u" if user_id is not None else "WHERE 1=1"
        base = {"u": user_id} if user_id is not None else {}

        day = _row(f"{scope} AND ts > :since", {**base, "since": now - timedelta(days=1)})
        month = _row(f"{scope} AND ts > :since", {**base, "since": now - timedelta(days=30)})
        total = _row(scope, base)

        with get_engine().begin() as conn:
            rows = conn.execute(_t(
                "SELECT model, COUNT(*), COALESCE(SUM(cost),0) FROM usage_log "
                + scope + " GROUP BY model ORDER BY 3 DESC"
            ), base).all()
        by_model = [
            {"model": r[0] or "unknown", "calls": int(r[1]), "cost": float(r[2])}
            for r in rows
        ]
        return {"day": day, "month": month, "total": total, "by_model": by_model}
    except Exception:
        empty = {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0,
                 "cost": 0.0, "calls": 0}
        return {"day": empty, "month": dict(empty), "total": dict(empty),
                "by_model": []}


def db_spend_since(user_id: int, since: datetime) -> float | None:
    """
    Claude spend recorded for one user since a moment. None if unreadable.

    Only Anthropic calls are metered (see TrackedMessages), which is
    exactly what a Claude credit balance is spent on.
    """
    try:
        from sqlalchemy import text as _t
        from db import get_engine

        with get_engine().begin() as conn:
            r = conn.execute(_t(
                "SELECT COALESCE(SUM(cost),0) FROM usage_log "
                "WHERE user_id = :u AND ts >= :since"
            ), {"u": user_id, "since": since}).first()
        return float(r[0])
    except Exception:
        return None


def balance_left(user_id: int) -> dict | None:
    """
    The user's Claude balance, counted down by recorded spend.

    {"set": 20.0, "set_at": "...", "spent": 2.58, "left": 17.42}, or None
    when no balance has been entered. An estimate: spend made with the
    same key outside this app is invisible here.
    """
    import auth_db

    b = auth_db.get_anthropic_balance(user_id)
    if b["amount"] is None or not b["set_at"]:
        return None
    since = datetime.fromisoformat(b["set_at"])
    spent = db_spend_since(user_id, since)
    return {
        "set": round(b["amount"], 2),
        "set_at": b["set_at"],
        "spent": None if spent is None else round(spent, 4),
        "left": None if spent is None else round(b["amount"] - spent, 2),
    }


def _db_load(since_ts: "datetime | None" = None) -> "list[dict] | None":
    """
    Usage rows from Postgres in the same shape as the JSONL records, so
    _aggregate and _avg_per_analysis work unchanged.

    Returns None — not [] — when the table cannot be read, so the caller
    can tell "no database" from "database with nothing in it" and fall
    back to the file only in the first case.

    Deliberately not user-scoped: the JSONL file never was either, and
    the person reading this panel is the one paying the bill.
    """
    try:
        from sqlalchemy import text as _t
        from db import get_engine

        sql = ("SELECT ts, ticker, operation, model, input_tokens, output_tokens,"
               "       cache_write, cache_read, cost FROM usage_log")
        params = {}
        if since_ts is not None:
            sql += " WHERE ts > :since"
            params["since"] = since_ts

        with get_engine().begin() as conn:
            rows = conn.execute(_t(sql), params).all()
    except Exception:
        return None

    out = []
    for ts, tkr, op, mdl, i, o, cw, cr, cost in rows:
        out.append({
            "ts": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
            "tkr": tkr or "", "op": op or "", "mdl": mdl or "",
            "in": int(i or 0), "out": int(o or 0),
            "cw": int(cw or 0), "cr": int(cr or 0),
            "$": float(cost or 0.0),
        })
    return out
