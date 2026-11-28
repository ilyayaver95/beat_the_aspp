"""
services/api_app.py
===================
Portfolio HTTP API — a Vercel Python function wrapping the existing
*_db.py modules. No business logic lives here: every endpoint is a thin
adapter over functions that already validate their input and scope every
query by user_id.

Trust model
-----------
This function is NOT called by the browser. The Next.js server verifies
the Auth.js session, then calls here with two headers:

    X-Internal-Secret : must equal INTERNAL_API_SECRET
    X-User-Id         : the id from the verified session

Without a matching secret every request is rejected, so `X-User-Id` can
never be chosen by a client. That header is the only source of user
identity — no endpoint accepts a user_id in a path, query or body.

Flat paths
----------
Every route is a SINGLE segment under /api/py, and record ids travel as
query params rather than path segments (?trade_id=12). That is forced by
the platform: Vercel's Python builder matches the catch-all filename
api/py/[...path].py against one segment only, so /api/py/portfolio/trades
never reaches this app — it falls through to the Next.js 404 handler.
Measured, not assumed.

Served on Vercel by api/py/[...path].py, whose filename makes Vercel's
filesystem router hand it every /api/py/* request with the original path
intact. That is why there is no rewrite: a plain api/index.py is routed
only on the exact path /api/index, and every sub-path 404s.

Local dev:
    uvicorn services.api_app:app --reload --port 8010
"""

from __future__ import annotations

import os
import secrets
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import auth_db  # noqa: E402
from alerts import email_sender  # noqa: E402
import db as _db  # noqa: E402
import portfolio_baseline_db as pbdb  # noqa: E402
from services.portfolio_service import build_snapshot, clear_price_cache, fetch_prices  # noqa: E402
from services.trade_picture import build_trade_picture  # noqa: E402

app = FastAPI(title="Beat the ASPP — Portfolio API", docs_url=None, redoc_url=None)

# Routes are declared once on this router and mounted under two prefixes
# (see the bottom of the file), because Vercel and local dev deliver
# different paths to the same app.
router = APIRouter()

_INTERNAL_SECRET = os.environ.get("INTERNAL_API_SECRET", "")

# Daily per-user cap on analysis runs. 0 disables the cap entirely —
# the owner's explicit choice (2026-08-12), accepting that each run is
# four LLM calls billed to the server's keys when a user has none of
# their own. Set ANALYSIS_MAX_RUNS_PER_DAY to a number to reinstate it.
MAX_RUNS_PER_DAY = int(os.environ.get("ANALYSIS_MAX_RUNS_PER_DAY", "0"))


# ── Auth dependency ───────────────────────────────────────────────

def require_secret(x_internal_secret: str = Header(default="")) -> None:
    """
    Check only the shared secret, with no user identity.

    Used by the password-reset endpoints: the caller is by definition
    not logged in, so there is no session to derive a user_id from. The
    secret still confines these routes to the Next.js server, keeping
    them off the open internet.
    """
    if not _INTERNAL_SECRET:
        raise HTTPException(503, "INTERNAL_API_SECRET is not configured.")
    if not secrets.compare_digest(x_internal_secret, _INTERNAL_SECRET):
        raise HTTPException(401, "Bad internal secret.")


def current_user_id(
    x_internal_secret: str = Header(default=""),
    x_user_id: str = Header(default=""),
) -> int:
    """
    Resolve the caller's user_id, or refuse the request.

    compare_digest keeps the secret check constant-time. A missing
    INTERNAL_API_SECRET fails closed — an unset env var must never mean
    "allow everyone".
    """
    require_secret(x_internal_secret)
    try:
        uid = int(x_user_id)
    except (TypeError, ValueError):
        raise HTTPException(401, "Missing or malformed X-User-Id.")
    if uid <= 0:
        raise HTTPException(401, "Invalid user id.")
    return uid


UserId = Depends(current_user_id)
SecretOnly = Depends(require_secret)


# ── Error handling ────────────────────────────────────────────────

@app.exception_handler(ValueError)
async def _value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
    """
    Surface the validators in portfolio_baseline_db as HTTP 400.

    Those messages ("Quantity must be a positive number.") are already
    user-facing, so the UI can show them directly instead of the rules
    being restated in TypeScript.
    """
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# ── Request models ────────────────────────────────────────────────

class MetaIn(BaseModel):
    free_cash: float
    as_of_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class PositionIn(BaseModel):
    ticker: str
    quantity: float
    avg_cost_per_share: float


class PositionsIn(BaseModel):
    positions: list[PositionIn]


class TradeIn(BaseModel):
    ticker: str
    action: str
    trade_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    quantity: float
    price_per_share: float
    notes: str = ""


class TransferIn(BaseModel):
    direction: str
    transfer_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount: float
    notes: str = ""


class FavoriteIn(BaseModel):
    ticker: str


# ── Health ────────────────────────────────────────────────────────

@router.get("/health")
def health() -> dict:
    """Unauthenticated. Reports which database the function resolved."""
    engine = _db.get_engine()
    return {
        "ok": True,
        "dialect": engine.dialect.name,
        "database": engine.url.database,
        # Whether password-reset email can be sent — distinguishes "env
        # vars not reaching the function" from "SMTP login failing".
        "email_configured": email_sender.is_configured(),
    }


@router.get("/health-quote")
def health_quote(ticker: str = "AAPL") -> dict:
    """
    Unauthenticated yfinance probe.

    Exists to answer the one question that decides the architecture:
    does Yahoo serve Vercel's datacenter IPs, or rate-limit them? A
    price of 0.0 here means yfinance is being blocked in production even
    though it works from a laptop.
    """
    prices = fetch_prices((ticker.upper(),))
    price = prices.get(ticker.upper(), 0.0)
    return {"ticker": ticker.upper(), "price": price, "ok": price > 0}


# ── Snapshot ──────────────────────────────────────────────────────

@router.get("/snapshot")
def portfolio_snapshot(user_id: int = UserId) -> dict:
    positions, summary, meta = build_snapshot(user_id)
    return {"positions": positions, "summary": summary, "meta": meta}


# ── Meta ──────────────────────────────────────────────────────────

@router.get("/meta")
def get_meta(user_id: int = UserId) -> dict:
    return pbdb.get_meta(user_id)


@router.put("/meta")
def put_meta(body: MetaIn, user_id: int = UserId) -> dict:
    pbdb.set_meta(user_id, body.free_cash, body.as_of_date)
    clear_price_cache()
    return pbdb.get_meta(user_id)


# ── Baseline positions ────────────────────────────────────────────

@router.get("/positions")
def get_positions(user_id: int = UserId) -> list[dict]:
    return pbdb.get_positions(user_id)


@router.put("/positions")
def put_positions(body: PositionsIn, user_id: int = UserId) -> list[dict]:
    """Replace the whole baseline. Mirrors the grid-save in the UI."""
    pbdb.replace_all_positions(
        user_id, [p.model_dump() for p in body.positions]
    )
    clear_price_cache()
    return pbdb.get_positions(user_id)


@router.delete("/positions")
def delete_position(ticker: str = Query(...), user_id: int = UserId) -> dict:
    pbdb.delete_position(user_id, ticker)
    return {"deleted": ticker.strip().upper()}


# ── Trades ────────────────────────────────────────────────────────

@router.get("/trades")
def get_trades(user_id: int = UserId) -> list[dict]:
    return pbdb.get_all_trades(user_id)


@router.post("/trades", status_code=201)
def post_trade(body: TradeIn, user_id: int = UserId) -> dict:
    trade_id = pbdb.add_trade(
        user_id, body.ticker, body.action, body.trade_date,
        body.quantity, body.price_per_share, body.notes,
    )
    clear_price_cache()
    return {"id": trade_id}


@router.patch("/trades")
def patch_trade(body: TradeIn, trade_id: int = Query(...), user_id: int = UserId) -> dict:
    pbdb.update_trade(
        trade_id, user_id, body.ticker, body.action, body.trade_date,
        body.quantity, body.price_per_share, body.notes,
    )
    clear_price_cache()
    return {"id": trade_id}


@router.delete("/trades")
def remove_trade(trade_id: int = Query(...), user_id: int = UserId) -> dict:
    pbdb.delete_trade(trade_id, user_id)
    clear_price_cache()
    return {"deleted": trade_id}


# ── Transfers ─────────────────────────────────────────────────────

@router.get("/transfers")
def get_transfers(user_id: int = UserId) -> list[dict]:
    return pbdb.get_all_transfers(user_id)


@router.post("/transfers", status_code=201)
def post_transfer(body: TransferIn, user_id: int = UserId) -> dict:
    transfer_id = pbdb.add_transfer(
        user_id, body.direction, body.transfer_date, body.amount, body.notes,
    )
    clear_price_cache()
    return {"id": transfer_id}


@router.patch("/transfers")
def patch_transfer(body: TransferIn, transfer_id: int = Query(...), user_id: int = UserId) -> dict:
    pbdb.update_transfer(
        transfer_id, user_id, body.direction, body.transfer_date,
        body.amount, body.notes,
    )
    clear_price_cache()
    return {"id": transfer_id}


@router.delete("/transfers")
def remove_transfer(transfer_id: int = Query(...), user_id: int = UserId) -> dict:
    pbdb.delete_transfer(transfer_id, user_id)
    clear_price_cache()
    return {"deleted": transfer_id}


# ── Favorites ─────────────────────────────────────────────────────

@router.get("/favorites")
def get_favorites(user_id: int = UserId) -> list[str]:
    return auth_db.get_favorites(user_id)


@router.post("/favorites", status_code=201)
def post_favorite(body: FavoriteIn, user_id: int = UserId) -> list[str]:
    auth_db.add_favorite(user_id, body.ticker)
    return auth_db.get_favorites(user_id)


@router.delete("/favorites")
def remove_favorite(ticker: str = Query(...), user_id: int = UserId) -> list[str]:
    auth_db.remove_favorite(user_id, ticker)
    return auth_db.get_favorites(user_id)


# ── Quotes ────────────────────────────────────────────────────────

@router.get("/quotes")
def quotes(tickers: str, user_id: int = UserId) -> dict[str, float]:
    """Comma-separated tickers -> last price. Backs the baseline editor."""
    wanted = tuple(
        t.strip().upper() for t in tickers.split(",") if t.strip()
    )[:50]
    if not wanted:
        return {}
    return fetch_prices(wanted)


# ── Mounting ──────────────────────────────────────────────────────
#
# Declaring routes on a router keeps the prefix in one place.


# ── Password reset ────────────────────────────────────────────────
#
# Two stages, mirroring _render_reset_tab() in auth.py: request a code
# by email, then redeem it with a new password. Both are secret-gated
# but user-less — the caller has no session yet.


class ResetRequestIn(BaseModel):
    email: str


class ResetConfirmIn(BaseModel):
    email: str
    code: str
    new_password: str


@router.post("/reset-request")
def reset_request(body: ResetRequestIn, _: None = SecretOnly) -> dict:
    """
    Issue a reset code and deliver it — by email when a transport exists,
    otherwise by RELAYING it to the site owner over Telegram, who passes
    it to the user through any channel they trust. Telegram is plain
    HTTPS, so it works on Vercel where outbound SMTP is blocked.

    The response NEVER reveals whether the address belongs to an
    account. `delivered`/`relayed` depend only on server configuration,
    which is identical for every address — so the endpoint still cannot
    be used to enumerate who is registered.
    """
    email = (body.email or "").strip()
    generic = {"ok": True, "delivered": True, "relayed": False}
    if not email:
        return generic

    # Config-only facts, deliberately independent of the email.
    can_email = email_sender.is_configured()
    owner_id = int(os.environ.get("OWNER_USER_ID", "1"))
    try:
        o_tok, o_chat = auth_db.get_telegram_credentials(owner_id)
    except Exception:
        o_tok, o_chat = None, None
    can_relay = bool(
        (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))
        or (o_tok and o_chat)
    )

    # None here means unknown email OR the 60s cooldown — either way the
    # caller is told the same story.
    code = auth_db.create_password_reset_code(email)

    if can_email:
        if code is None:
            return generic
        result = email_sender.send_email(
            to_addr=email,
            subject="Your Beat the ASPP password reset code",
            body=(
                f"Your password reset code is: {code}\n\n"
                "It expires in 15 minutes and can only be used once.\n\n"
                "If you did not request this, you can ignore this email — "
                "your password has not changed."
            ),
        )
        if result.get("sent"):
            return generic
        print(f"[reset-request] email send failed: {result.get('error')}")
        # Email was CLAIMED by config but failed. Still relay the code to
        # the owner so the user can be helped — but respond GENERIC, the
        # same answer an unknown address got two branches up. Answering
        # "relayed" here and "delivered" there would make account
        # existence readable off the response shape.
        if can_relay:
            from alerts.telegram import send_alert
            send_alert(
                "🔑 <b>Password reset requested</b> (email transport failing)\n"
                f"Account: {email}\nCode: <code>{code}</code>\n"
                "Valid 15 minutes, single use.",
                token=o_tok or None,
                chat_id=o_chat or None,
            )
        return generic

    if can_relay:
        if code:
            from alerts.telegram import send_alert
            r = send_alert(
                "🔑 <b>Password reset requested</b>\n"
                f"Account: {email}\n"
                f"Code: <code>{code}</code>\n"
                "Valid 15 minutes, single use.\n"
                "Send it to the user only if the request is legitimate.",
                token=o_tok or None,
                chat_id=o_chat or None,
            )
            if not r.get("success"):
                print(f"[reset-request] telegram relay failed: {r.get('error')}")
        return {"ok": True, "delivered": False, "relayed": True}

    return {"ok": True, "delivered": False, "relayed": False}


@router.post("/reset-confirm")
def reset_confirm(body: ResetConfirmIn, _: None = SecretOnly) -> dict:
    """
    Redeem a code and set the new password.

    auth_db.reset_password_with_code raises ValueError when the new
    password fails validation (too short, too long) — the global handler
    turns that into a 400 carrying the specific reason. A False return
    means the code itself was wrong, expired, or already spent.
    """
    ok = auth_db.reset_password_with_code(
        email=(body.email or "").strip(),
        code=body.code,
        new_password=body.new_password,
    )
    if not ok:
        raise HTTPException(400, "That code is invalid, expired, or already used.")
    return {"ok": True}


# ── Accounts ──────────────────────────────────────────────────────


class RegisterIn(BaseModel):
    username: str
    email: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/register", status_code=201)
def register(body: RegisterIn, _: None = SecretOnly) -> dict:
    """
    Create an account. Secret-gated but user-less — signing up is the one
    thing you do without a session.

    Unlike the reset endpoints, this one DOES report "username taken" and
    "email already registered". That is unavoidable: the caller has to be
    told why their signup failed. auth_db.register_user raises ValueError
    with the specific reason and the global handler turns it into a 400.
    """
    user = auth_db.register_user(
        username=body.username,
        password=body.password,
        email=body.email,
    )
    return {"id": user["id"], "username": user["username"], "email": user["email"]}


@router.get("/me")
def me(user_id: int = UserId) -> dict:
    """The signed-in account. Never returns password_hash."""
    user = auth_db.get_user_by_id(user_id)
    if user is None:
        raise HTTPException(404, "Account not found.")
    return {
        "id": user["id"],
        "username": user["username"],
        "email": user.get("email") or "",
        "has_password": bool(user.get("password_hash")),
        "is_google": bool(user.get("google_sub")),
    }


@router.post("/change-password")
def change_password(body: ChangePasswordIn, user_id: int = UserId) -> dict:
    """
    Change the signed-in user's password.

    user_id comes from the verified session, never the body, so one
    account can never change another's password.
    """
    auth_db.change_password(
        user_id=user_id,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    return {"ok": True}


# ── Trade picture ─────────────────────────────────────────────────

@router.get("/trade-picture")
def trade_picture(ticker: str = Query(...), user_id: int = UserId) -> dict:
    """
    Price history for one ticker with the caller's own executions marked.

    Returns raw points rather than a rendered chart: plotly is 63 MB the
    function does not need, and the React side draws it as SVG.

    A baseline holding has no trade row, so one is synthesised from the
    baseline position — otherwise a ticker you have held since before
    you started logging trades would show an empty chart.
    """
    t = ticker.strip().upper()
    trades = pbdb.get_trades_for_ticker(user_id, t)

    baseline = next(
        (p for p in pbdb.get_positions(user_id) if p["ticker"] == t), None
    )
    if baseline and baseline["quantity"] > 0:
        meta = pbdb.get_meta(user_id)
        trades = [{
            "ticker": t,
            "action": "BUY",
            "trade_date": meta.get("as_of_date") or "",
            "quantity": baseline["quantity"],
            "price_per_share": baseline["avg_cost_per_share"],
            "notes": "baseline",
        }] + trades

    return build_trade_picture(t, trades)


# ── Analysis ──────────────────────────────────────────────────────
#
# orchestrator and its agent/tool tree are imported lazily inside the
# handler, not at module scope: this file also serves every portfolio
# request, and pulling the LLM stack in on import would add seconds to
# each of those cold starts for no benefit.


# Providers this deployment can run. Ollama is absent deliberately: it
# needs localhost:11434, which does not exist on a serverless host.
ANALYSIS_PROVIDERS = ("groq", "gemini", "api", "local")


class AnalyzeIn(BaseModel):
    ticker: str
    # Defaults to a FREE provider. Anthropic must never be the fallback
    # for a malformed request — that spends real money on a typo.
    provider: str = "groq"
    model: str | None = None


def _runs_in_last_day(user_id: int) -> int:
    """How many analyses this user has started in the last 24 hours."""
    from sqlalchemy import text as _t
    with _db.get_engine().begin() as conn:
        conn.execute(_t(
            "CREATE TABLE IF NOT EXISTS analysis_runs ("
            "  id SERIAL PRIMARY KEY,"
            "  user_id INTEGER NOT NULL,"
            "  ticker VARCHAR(16) NOT NULL,"
            "  created_at TIMESTAMPTZ NOT NULL)"
        ) if _db.is_postgres() else _t(
            "CREATE TABLE IF NOT EXISTS analysis_runs ("
            "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  user_id INTEGER NOT NULL,"
            "  ticker VARCHAR(16) NOT NULL,"
            "  created_at TIMESTAMP NOT NULL)"
        ))
        row = conn.execute(_t(
            "SELECT COUNT(*) FROM analysis_runs "
            "WHERE user_id = :u AND created_at > :since"
        ), {"u": user_id, "since": datetime.now(timezone.utc) - timedelta(days=1)}).first()
    return int(row[0]) if row else 0


def _record_run(user_id: int, ticker: str) -> None:
    from sqlalchemy import text as _t
    with _db.get_engine().begin() as conn:
        conn.execute(_t(
            "INSERT INTO analysis_runs (user_id, ticker, created_at) "
            "VALUES (:u, :t, :now)"
        ), {"u": user_id, "t": ticker, "now": datetime.now(timezone.utc)})


@router.get("/analyses")
def list_analyses(_: int = UserId) -> list[dict]:
    """
    Every stored analysis, newest first.

    Not user-scoped, matching analysis_store: the rows are derived from
    public market data and identical for everyone, so one LLM run serves
    all accounts instead of one per account.
    """
    import analysis_store
    return analysis_store.list_all_analyses()


@router.get("/analysis")
def get_analysis(ticker: str = Query(...), _: int = UserId) -> dict:
    import analysis_store
    data = analysis_store.load_analysis(ticker)
    if data is None:
        raise HTTPException(404, f"No stored analysis for {ticker.upper()}.")
    data["age_days"] = analysis_store.get_analysis_age_days(ticker)
    return data


@router.get("/analysis-quota")
def analysis_quota(user_id: int = UserId) -> dict:
    used = _runs_in_last_day(user_id)
    if MAX_RUNS_PER_DAY <= 0:
        # limit 0 = uncapped; the UI hides the counter entirely.
        return {"used": used, "limit": 0, "remaining": 0}
    return {"used": used, "limit": MAX_RUNS_PER_DAY,
            "remaining": max(0, MAX_RUNS_PER_DAY - used)}


@router.post("/analyze")
def analyze(body: AnalyzeIn, user_id: int = UserId) -> dict:
    """
    Run the full three-agent analysis for one ticker and store it.

    Rate-limited per user because each run costs real money on the
    server's own API keys, and anyone can register.
    """
    ticker = body.ticker.strip().upper()
    if not ticker or len(ticker) > 10:
        raise ValueError("Ticker must be 1-10 characters.")
    if body.provider not in ANALYSIS_PROVIDERS:
        raise ValueError(
            f"Unknown provider '{body.provider}'. "
            f"Choose one of: {', '.join(ANALYSIS_PROVIDERS)}."
        )

    import analysis_store
    from orchestrator import run_analysis

    # The caller's own key wins, so a run bills their quota rather than
    # the server's. Passed explicitly — never via os.environ, which is
    # shared by every concurrent invocation in this process.
    keys = auth_db.get_api_keys(user_id)
    user_key = {
        "groq": keys["groq_key"],
        "gemini": keys["gemini_key"],
        "api": keys["anthropic_key"],
    }.get(body.provider, "") or None

    # A self-hosted endpoint is fetched BY THE SERVER. On a deployment
    # with open registration that is a request-forgery vector: whatever
    # the server can reach, a signed-in user can point this at. The URL
    # is restricted to http/https in auth_db; a hardened deployment
    # should also block private ranges, or drop this provider entirely.
    local_cfg = auth_db.get_local_llm(user_id)
    base_url = None
    if body.provider == "local":
        base_url = local_cfg["base_url"] or os.environ.get("LOCAL_LLM_BASE_URL")
        if not base_url:
            raise HTTPException(
                400,
                "No local model endpoint set. Add one on the Account page, "
                "e.g. http://localhost:1234/v1",
            )
        if not body.model and not local_cfg["model"]:
            raise HTTPException(400, "Set the local model name on the Account page.")

    # Tag every LLM call in this request with the caller, so the cost
    # panel can show their own spend rather than everyone's.
    import cost_tracker as _ct
    _ct.set_user(user_id)

    # Quota last: everything above is a validation error that costs
    # nothing to reject, and reporting "out of quota" for a bad provider
    # or a missing key hides the actual problem.
    if user_key is None and body.provider != "local":
        env_var = {
            "groq": "GROQ_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "api": "ANTHROPIC_API_KEY",
        }[body.provider]
        server_has = bool(os.environ.get(env_var)) or (
            body.provider == "gemini" and bool(os.environ.get("GOOGLE_API_KEY"))
        )
        if not server_has:
            raise HTTPException(
                400,
                f"No API key for {body.provider}. Add one on the Account "
                "page, or pick a provider that has one.",
            )

    used = _runs_in_last_day(user_id)
    if MAX_RUNS_PER_DAY > 0 and used >= MAX_RUNS_PER_DAY:
        raise HTTPException(
            429,
            f"You have used all {MAX_RUNS_PER_DAY} analyses for today. "
            "The limit resets 24 hours after each run. Adding your own API "
            "key on the Account page does not change this limit.",
        )

    _record_run(user_id, ticker)
    try:
        run_analysis(
            ticker=ticker,
            stream_output=False,   # nothing is reading stdout here
            llm_provider=body.provider,
            # The stored local model name applies ONLY to the local
            # provider. Falling back to it unconditionally sent
            # "qwen/qwen3.5-9b" to Groq and Gemini, which both 404'd.
            llm_model=(
                body.model
                or (local_cfg["model"] if body.provider == "local" else "")
                or None
            ),
            open_browser=False,    # there is no browser on the server
            api_key=user_key,
            base_url=base_url,
        )
    except Exception as e:
        raise HTTPException(502, f"Analysis failed: {e}")

    data = analysis_store.load_analysis(ticker)
    if data is None:
        raise HTTPException(502, "Analysis ran but produced no stored result.")
    data["age_days"] = analysis_store.get_analysis_age_days(ticker)
    return data


@router.get("/report", response_class=HTMLResponse)
def report(ticker: str = Query(...), _: int = UserId) -> HTMLResponse:
    """
    The stored HTML report for a ticker, served verbatim.

    This is the exact markup report_generator produces for a local run —
    same chart, same tables, same news — rather than a second rendering
    that would drift from it.
    """
    import analysis_store
    html = analysis_store.load_report_html(ticker)
    if not html:
        raise HTTPException(
            404,
            f"No stored report for {ticker.upper()}. Analyses run before "
            "reports were stored have only the summary — run it again.",
        )
    return HTMLResponse(content=html)


# ── Settings: bring-your-own keys and Telegram alerts ─────────────


class SettingsIn(BaseModel):
    """
    Absent field = leave the stored value alone.
    Empty string = clear it.

    Not "" for both. A whitelist that forgets a field would otherwise
    wipe it while still returning 200 — which is exactly how gemini_key
    was being discarded.
    """
    anthropic_key: str | None = None
    groq_key: str | None = None
    gemini_key: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    local_base_url: str | None = None
    local_model: str | None = None


class TelegramTestIn(BaseModel):
    bot_token: str = ""
    chat_id: str = ""


def _mask(secret: str | None) -> str:
    """Show enough to recognise a key, never enough to use it."""
    if not secret:
        return ""
    return f"…{secret[-4:]}" if len(secret) > 4 else "…"


@router.get("/settings")
def get_settings(user_id: int = UserId) -> dict:
    """
    The user's own keys and alert settings.

    Secrets come back MASKED. A settings screen only needs to show
    whether something is configured; sending the real value back to the
    browser on every page load would put it in memory, in logs and in
    any proxy cache for no benefit.
    """
    keys = auth_db.get_api_keys(user_id)
    tg_token, tg_chat = auth_db.get_telegram_credentials(user_id)
    local = auth_db.get_local_llm(user_id)
    return {
        # Not masked: an endpoint is configuration, not a secret, and it
        # has to be visible to be corrected.
        "local_base_url": local["base_url"],
        "local_model": local["model"],
        "anthropic_key_set": bool(keys["anthropic_key"]),
        "anthropic_key_hint": _mask(keys["anthropic_key"]),
        "groq_key_set": bool(keys["groq_key"]),
        "groq_key_hint": _mask(keys["groq_key"]),
        "gemini_key_set": bool(keys["gemini_key"]),
        "gemini_key_hint": _mask(keys["gemini_key"]),
        "telegram_configured": bool(tg_token and tg_chat),
        "telegram_token_hint": _mask(tg_token),
        "telegram_chat_id": tg_chat or "",
        # Whether the server has its own fallback keys at all.
        "server_has_anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "server_has_groq": bool(os.environ.get("GROQ_API_KEY")),
        "server_has_gemini": bool(
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        ),
    }


@router.put("/settings")
def put_settings(body: SettingsIn, user_id: int = UserId) -> dict:
    """
    Save keys and alert settings.

    A field left out is untouched; an explicit empty string clears it.
    That distinction matters because the read is masked, so the UI can
    never echo back what is already stored — without it, any request
    that omitted a field would erase it.
    """
    current = auth_db.get_api_keys(user_id)

    def merged(sent: str | None, stored: str) -> str:
        return stored if sent is None else sent.strip()

    auth_db.set_api_keys(
        user_id,
        anthropic_key=merged(body.anthropic_key, current["anthropic_key"]),
        groq_key=merged(body.groq_key, current["groq_key"]),
        gemini_key=merged(body.gemini_key, current["gemini_key"]),
    )

    local = auth_db.get_local_llm(user_id)
    auth_db.set_local_llm(
        user_id,
        base_url=merged(body.local_base_url, local["base_url"]),
        model=merged(body.local_model, local["model"]),
    )

    tg_token, tg_chat = auth_db.get_telegram_credentials(user_id)
    new_token = merged(body.telegram_bot_token, tg_token or "")
    new_chat = merged(body.telegram_chat_id, tg_chat or "")
    if new_token and new_chat:
        auth_db.set_telegram_credentials(user_id, new_token, new_chat)
    else:
        auth_db.clear_telegram_credentials(user_id)

    return get_settings(user_id)


@router.post("/telegram-test")
def telegram_test(body: TelegramTestIn, user_id: int = UserId) -> dict:
    """
    Send a test message. Ports the Test button at app.py:316.

    Falls back to the stored credentials so the button works without
    retyping a token that is already saved.
    """
    token = (body.bot_token or "").strip()
    chat = (body.chat_id or "").strip()
    if not (token and chat):
        stored_token, stored_chat = auth_db.get_telegram_credentials(user_id)
        token = token or (stored_token or "")
        chat = chat or (stored_chat or "")
    if not (token and chat):
        raise HTTPException(400, "Enter a bot token and a chat id first.")

    from alerts.telegram import send_alert

    user = auth_db.get_user_by_id(user_id)
    result = send_alert(
        f"✅ Beat the ASPP test message for <b>{user['username'] if user else 'you'}</b>",
        token=token,
        chat_id=chat,
    )
    if not result.get("success"):
        raise HTTPException(400, f"Telegram rejected it: {result.get('error')}")
    return {"ok": True}


# ── Favourites grid ───────────────────────────────────────────────


@router.get("/favorites-grid")
def favorites_grid(user_id: int = UserId) -> list[dict]:
    """
    Each favourite with its stored verdict and a live price.

    Ports the card grid at app.py:787. Reads the stored analysis rather
    than running one — the grid must be cheap to open, and a page load
    that silently spent LLM credits on 23 tickers would be indefensible.
    Use Scan to refresh.
    """
    tickers = auth_db.get_favorites(user_id)
    if not tickers:
        return []

    import analysis_store

    prices = fetch_prices(tuple(tickers), stale_ok=True)
    stored = {a["ticker"]: a for a in analysis_store.list_all_analyses()}

    out = []
    for t in tickers:
        a = stored.get(t)
        price = prices.get(t, 0.0)
        row = {
            "ticker": t,
            "current_price": price,
            "company_name": None,
            "verdict": None,
            "composite_score": None,
            "analysis_date": None,
            "age_days": None,
            "analysed_price": None,
            "change_since_pct": None,
            "support_levels": [],
        }
        if a:
            # Age computed from the summary row itself. The old call,
            # get_analysis_age_days(t), re-loaded the full analysis per
            # ticker — an N+1 of 23 queries for a timestamp we already
            # have in hand.
            age_days = None
            try:
                from datetime import datetime as _dt
                raw = a.get("analysis_date") or ""
                try:
                    parsed = _dt.strptime(raw, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    parsed = _dt.strptime(raw[:10], "%Y-%m-%d")
                age_days = (_dt.now() - parsed).total_seconds() / 86400
            except Exception:
                pass
            row.update({
                "company_name": a.get("company_name"),
                "verdict": a.get("verdict"),
                "composite_score": a.get("composite_score"),
                "analysis_date": a.get("analysis_date"),
                "age_days": age_days,
                "analysed_price": a.get("current_price"),
                "support_levels": a.get("support_levels") or [],
            })
            # How far the price has moved since the verdict was formed —
            # the number that says whether it is still worth acting on.
            was = a.get("current_price") or 0
            if was and price:
                row["change_since_pct"] = round((price - was) / was * 100, 2)
        out.append(row)
    # Latest-analysed first; alphabetical within the same run and for the
    # never-analysed tail. Two stable passes: alpha, then date descending
    # ("" sorts after every real date under reverse).
    out.sort(key=lambda r: r["ticker"])
    out.sort(key=lambda r: r.get("analysis_date") or "", reverse=True)
    return out


# ── Costs and history ─────────────────────────────────────────────


@router.get("/costs")
def costs(scope: str = Query("me"), user_id: int = UserId) -> dict:
    """
    Token and spend totals. Ports the cost panel at app.py:498.

    Defaults to this user's own spend. scope=all shows the whole
    deployment, which is what the person paying the bill wants to see.
    """
    import cost_tracker
    owner_id = int(os.environ.get("OWNER_USER_ID", "1"))
    # Deployment-wide spend is the bill-payer's business; everyone else
    # is silently scoped to themselves whatever they ask for.
    if scope == "all" and user_id != owner_id:
        scope = "me"
    return cost_tracker.db_stats(None if scope == "all" else user_id)


@router.get("/analysis-history")
def analysis_history(ticker: str = Query(...), _: int = UserId) -> list[dict]:
    """Every stored run for a ticker, newest first."""
    import analysis_store
    return analysis_store.list_history(ticker)


@router.get("/analysis-history-entry")
def analysis_history_entry(entry_id: int = Query(...), _: int = UserId) -> dict:
    """One historical run. report_html is stripped — fetch it separately."""
    import analysis_store
    data = analysis_store.load_history_entry(entry_id)
    if data is None:
        raise HTTPException(404, "No such analysis in the history.")
    data.pop("report_html", None)
    return data


@router.get("/history-report", response_class=HTMLResponse)
def history_report(entry_id: int = Query(...), _: int = UserId) -> HTMLResponse:
    """The stored HTML report for one historical run."""
    import analysis_store
    data = analysis_store.load_history_entry(entry_id)
    if data is None or not data.get("report_html"):
        raise HTTPException(404, "That run has no stored report.")
    return HTMLResponse(content=data["report_html"])


# Where a user gets a key for each provider — the "Get a key" link.
KEY_URLS = {
    "groq": "https://console.groq.com/keys",
    "gemini": "https://aistudio.google.com/apikey",
    "api": "https://console.anthropic.com/settings/keys",
}
KEY_FIELDS = {"groq": "groq_key", "gemini": "gemini_key", "api": "anthropic_key"}


def _server_key(provider: str) -> str:
    if provider == "gemini":
        return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    return os.environ.get(
        {"groq": "GROQ_API_KEY", "api": "ANTHROPIC_API_KEY"}[provider], ""
    )


@router.get("/models")
def models(user_id: int = UserId) -> dict:
    """
    Providers, their models, and whether each model can be used right now.

    Returned as a list rather than a fixed set so the UI renders whatever
    exists instead of hardcoding buttons — adding a provider to
    services/model_catalog.py is the only change needed to surface it.

    Each model carries a status (available / deprecated / unavailable /
    unknown / nokey) from a live, cached check against the provider with
    the key a run would actually use — the user's own, else the server's.

    Ollama is absent on purpose: it talks to localhost:11434, which does
    not exist on a serverless host. It stays a local-only option.
    """
    import cost_tracker
    from services import model_catalog as mc

    keys = auth_db.get_api_keys(user_id)
    effective = {
        p: keys[KEY_FIELDS[p]] or _server_key(p) for p in ("groq", "gemini", "api")
    }
    statuses = mc.statuses_for(effective)

    meta = {
        "groq": ("Groq", "free tier"),
        "gemini": ("Gemini", "free tier"),
        "api": ("Claude", "paid"),
    }
    providers = []
    for pid, (label, note) in meta.items():
        st_ = statuses[pid]
        providers.append({
            "id": pid,
            "label": label,
            "note": note,
            "models": [m["id"] for m in st_["models"]],
            "model_status": st_["models"],
            "key_state": st_["key_state"],
            "key_error": st_["error"].removeprefix("rejected: "),
            "key_url": KEY_URLS[pid],
            "key_hint": _mask(keys[KEY_FIELDS[pid]]),
            "user_key": bool(keys[KEY_FIELDS[pid]]),
            "server_key": bool(_server_key(pid)),
            "paid": pid == "api",
        })
    # Only the paid provider has money to run out of.
    providers[-1]["balance"] = cost_tracker.balance_left(user_id)

    local = auth_db.get_local_llm(user_id)
    local_url = local["base_url"] or os.environ.get("LOCAL_LLM_BASE_URL") or ""
    # Ask the server what it actually serves instead of showing only the
    # one name saved on the Account page. An app that downloads models
    # (Bionic, LM Studio) gains and loses them as the user pulls them,
    # and a hand-typed id has to match the server's spelling exactly.
    # The timeout is short because this runs on every page load; an
    # endpoint that is off costs a moment and falls back to the saved
    # name rather than emptying the picker.
    discovered: list[str] = []
    local_err = ""
    if local_url:
        from llm_client import probe_local_models
        discovered, local_err = probe_local_models(local_url, timeout=2.5)
    saved = local["model"]
    local_models = ([saved] if saved else []) + [m for m in discovered if m != saved]

    def _local_status(m: str) -> dict:
        if not local_url:
            return {"id": m, "status": "nokey", "detail": "Set an endpoint first",
                    "replacement": None}
        if local_err:
            return {"id": m, "status": "unknown", "detail": local_err,
                    "replacement": None}
        if m in discovered:
            return {"id": m, "status": "available", "detail": "Loaded on your server",
                    "replacement": None}
        return {"id": m, "status": "unavailable",
                "detail": "Your server is not serving this model", "replacement": None}

    providers.append({
        "id": "local",
        "label": "Local",
        "note": saved or (f"{len(discovered)} models" if discovered else "self-hosted"),
        "models": local_models,
        "model_status": [_local_status(m) for m in local_models],
        "key_state": "ok" if local_url and not local_err else (
            "unchecked" if local_url else "missing"),
        "key_error": local_err,
        "key_url": "",
        "key_hint": "",
        "user_key": bool(local["base_url"]),
        "server_key": bool(os.environ.get("LOCAL_LLM_BASE_URL")),
        "paid": False,
    })

    for p in providers:
        p["available"] = (p["user_key"] or p["server_key"]) and p["key_state"] != "rejected"
    return {"providers": providers}


class KeyIn(BaseModel):
    provider: str
    key: str = ""


@router.post("/provider-key")
def save_provider_key(body: KeyIn, user_id: int = UserId) -> dict:
    """
    Check a key against the provider, then save it — or remove it.

    Checking first means a typo is reported where it was typed, instead
    of surfacing later as a failed analysis. The check lists the
    provider's models, which costs no tokens. An empty key removes the
    stored one, falling back to the server's key if there is one.
    """
    from services import model_catalog as mc

    if body.provider not in KEY_FIELDS:
        raise HTTPException(400, f"Unknown provider '{body.provider}'.")
    key = body.key.strip()
    field = KEY_FIELDS[body.provider]
    current = auth_db.get_api_keys(user_id)

    if key:
        mc.forget(body.provider, key)
        live, err = mc.live_models(body.provider, key)
        if err.startswith("rejected:"):
            raise HTTPException(400, err.removeprefix("rejected: ") +
                                " Check that you copied the whole key.")
        if live is None:
            raise HTTPException(502, err or "Could not reach the provider to check the key.")
    if current[field]:
        mc.forget(body.provider, current[field])

    try:
        auth_db.set_api_keys(user_id, **{**current, field: key})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return models(user_id)


class BalanceIn(BaseModel):
    amount: float | None = None


@router.put("/anthropic-balance")
def put_anthropic_balance(body: BalanceIn, user_id: int = UserId) -> dict:
    """Record the Claude console balance as of now; null clears it."""
    import cost_tracker

    try:
        auth_db.set_anthropic_balance(user_id, body.amount)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"balance": cost_tracker.balance_left(user_id)}


@router.get("/local-models")
def local_models(base_url: str = Query(""), user_id: int = UserId) -> dict:
    """
    What the user's self-hosted server currently offers.

    Takes an optional base_url so the Account page can probe an endpoint
    that has been typed but not yet saved — otherwise the user has to
    save a guess before finding out whether it works.

    Same caveat as /analyze: this fetch happens ON THE SERVER, so on an
    open-registration deployment it reaches whatever the server reaches.
    The scheme check mirrors auth_db; a hardened deployment should also
    block private ranges.
    """
    url = (
        (base_url or "").strip()
        or auth_db.get_local_llm(user_id)["base_url"]
        or os.environ.get("LOCAL_LLM_BASE_URL")
        or ""
    ).rstrip("/")
    if not url:
        return {"base_url": "", "models": [], "error":
                "No endpoint set. Add one, e.g. http://localhost:1234/v1"}
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(400, "The endpoint must start with http:// or https://")

    from llm_client import probe_local_models
    models, error = probe_local_models(url)
    return {"base_url": url, "models": models, "error": error}


# ── Live quote ────────────────────────────────────────────────────


@router.get("/quote")
def quote(ticker: str = Query(...), _: int = UserId) -> dict:
    """
    Everything worth showing about ONE ticker, for the live popup.

    Distinct from /quotes, which returns just the last price for many
    tickers at once and backs the portfolio snapshot.
    """
    from services.quote_service import get_quote

    t = ticker.strip().upper()
    if not t or len(t) > 12:
        raise ValueError("Ticker must be 1-12 characters.")
    return get_quote(t)


app.include_router(router, prefix="/api/py")
