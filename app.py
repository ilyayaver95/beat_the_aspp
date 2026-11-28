"""
app.py
======
Streamlit web UI for Beat the ASPP.

USAGE:
  streamlit run app.py

FEATURES:
  - Type any ticker → run full AI analysis
  - Save tickers to a Favorites list (persisted to data/favorites.json)
  - One-click re-analysis from favorites
  - View cached past analyses without re-running (date shown in sidebar)
  - Choose LLM provider: Anthropic API or local Ollama
  - Analysis result is embedded inline as a scrollable HTML report
"""

import json
import os
import glob
import html
import traceback
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()  # loads .env locally

# ── SSL fix for corporate networks with MITM inspection ───────────────
# truststore makes Python's ssl module use the OS trust store (Windows
# cert store, macOS Keychain, Linux ca-certificates). On Streamlit Cloud
# this is a no-op since the OS store already contains public CAs.
try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
    os.environ.setdefault("CURL_CA_BUNDLE", certifi.where())
except ImportError:
    pass

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

# Local-only escape hatch for yfinance (curl_cffi bypasses Python ssl).
# Set DISABLE_CURL_SSL_VERIFY=1 in your local .env when behind a corporate
# firewall. Never set this in production.
if os.environ.get("DISABLE_CURL_SSL_VERIFY") == "1":
    try:
        from curl_cffi import requests as _curl_requests
        _orig_request = _curl_requests.Session.request
        def _no_verify_request(self, *args, **kwargs):
            kwargs.setdefault("verify", False)
            return _orig_request(self, *args, **kwargs)
        _curl_requests.Session.request = _no_verify_request
    except ImportError:
        pass

import streamlit as st
import streamlit.components.v1 as components
from cost_tracker import tracker as _cost_tracker, predict_analysis_cost

# Streamlit Cloud stores secrets in st.secrets, not os.environ.
# Sync them so libraries like the Anthropic SDK can read them normally.
_secrets_sync_status = "no st.secrets access"
_secrets_sync_keys = []
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, str) and _k not in os.environ:
            os.environ[_k] = _v
            _secrets_sync_keys.append(_k)
    _secrets_sync_status = f"synced {len(_secrets_sync_keys)} keys: {_secrets_sync_keys}"
except Exception as _e:
    _secrets_sync_status = f"st.secrets failed: {type(_e).__name__}: {_e}"

# Snapshot any deployer-provided keys ONCE at startup. After this, env vars
# are managed per-session from st.session_state via _apply_user_keys().
_DEPLOYER_ANTHROPIC_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
_DEPLOYER_GROQ_KEY      = os.environ.get("GROQ_API_KEY", "")
_DEPLOYER_GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")


def _apply_user_keys(user_id: int | None = None) -> None:
    """
    Apply this user's API keys to os.environ.

    Precedence: key typed this session > key saved on the account >
    deployer key from .env.

    Keys saved on the account are the same ones the web app uses, so a
    key entered in either place works in both. They were previously
    session-only, which meant re-pasting them on every rerun and no
    sharing with the deployed app at all.
    """
    saved = {"anthropic_key": "", "groq_key": "", "gemini_key": ""}
    uid = user_id or st.session_state.get("_uid")
    if uid:
        try:
            saved = _api_keys_for(uid)
        except Exception:
            pass

    user_anth = st.session_state.get("user_anthropic_key", "").strip()
    user_groq = st.session_state.get("user_groq_key", "").strip()
    user_gem = st.session_state.get("user_gemini_key", "").strip()

    for env_name, typed, stored, deployer in (
        ("ANTHROPIC_API_KEY", user_anth, saved["anthropic_key"], _DEPLOYER_ANTHROPIC_KEY),
        ("GROQ_API_KEY", user_groq, saved["groq_key"], _DEPLOYER_GROQ_KEY),
        ("GEMINI_API_KEY", user_gem, saved["gemini_key"], _DEPLOYER_GEMINI_KEY),
    ):
        effective = typed or stored or deployer
        if effective:
            os.environ[env_name] = effective
        else:
            os.environ.pop(env_name, None)


_apply_user_keys()

# ── Page config ────────────────────────────────────────────────────
st.set_page_config(
    page_title="Beat the ASPP",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Authentication gate ───────────────────────────────────────────
# All app state below is keyed off the logged-in user, so this MUST
# come before any data loading.
from auth import require_login, render_sidebar_user_box
import auth_db

_USER = require_login()
_USER_ID = int(_USER["id"])


# ── Helpers ────────────────────────────────────────────────────────
@st.cache_data(ttl=300, show_spinner=False)
def _favorites_for(user_id: int) -> list[str]:
    """
    The favourites list, cached across reruns.

    Read on every rerun to build the sidebar, and a remote round trip
    measured ~640 ms — paid on every click for a list that only changes
    when the user edits it. save_favorites is the single write path, so
    invalidating there is sufficient.
    """
    return auth_db.get_favorites(user_id)


# Account settings, read on every rerun to draw the sidebar. Three
# separate round trips measured ~2.0s per interaction for values that
# change only when the user saves them.
@st.cache_data(ttl=300, show_spinner=False)
def _api_keys_for(user_id: int):
    return auth_db.get_api_keys(user_id)


@st.cache_data(ttl=300, show_spinner=False)
def _telegram_for(user_id: int):
    return auth_db.get_telegram_credentials(user_id)


@st.cache_data(ttl=300, show_spinner=False)
def _local_llm_for(user_id: int):
    return auth_db.get_local_llm(user_id)


@st.cache_data(ttl=60, show_spinner=False)
def _local_models_for(base_url: str) -> list[str]:
    """
    Models the self-hosted server currently serves.

    Cached because Streamlit reruns this script on every interaction and
    the answer changes only when the user loads a different model in
    their app. The 60s TTL is short enough that a newly downloaded model
    shows up without a restart.
    """
    from llm_client import get_available_local_models
    return get_available_local_models(base_url, timeout=3)


def _invalidate_account() -> None:
    """Call after any write to account settings."""
    for f in (_api_keys_for, _telegram_for, _local_llm_for):
        f.clear()


def load_favorites() -> list[str]:
    return _favorites_for(_USER_ID)


def save_favorites(favs: list[str]) -> None:
    auth_db.set_favorites(_USER_ID, favs)
    _favorites_for.clear()      # the cached copy is now wrong


def get_saved_reports(ticker: str) -> list[tuple[str, str]]:
    """Return [(date_str, html_path), ...] sorted newest-first for the given ticker."""
    matches = glob.glob(f"reports/{ticker}_*.html")
    results = []
    for path in matches:
        filename = os.path.basename(path)
        # Expected format: TICKER_YYYY-MM-DD.html
        date_part = filename[len(ticker) + 1:].replace(".html", "")
        # Only keep entries whose date part looks like a date
        if len(date_part) == 10 and date_part[4] == "-" and date_part[7] == "-":
            results.append((date_part, path))
    return sorted(results, reverse=True)  # newest first


def run_analysis_cached(ticker: str, provider: str, model: str,
                        period: str = "1y", progress_callback=None,
                        base_url: str | None = None) -> tuple:
    """Run the full analysis and return (FinalReport, html_path)."""
    from orchestrator import run_analysis
    report = run_analysis(
        ticker=ticker,
        period=period,
        stream_output=False,
        llm_provider=provider,
        # "api" is the only provider whose model is fixed by the client.
        llm_model=model if provider != "api" else None,
        progress_callback=progress_callback,
        open_browser=False,  # Streamlit renders the HTML inline; no popup tabs.
        base_url=base_url,
    )
    date_str = datetime.now().strftime("%Y-%m-%d")
    pattern = f"reports/{ticker}_{date_str}.html"
    matches = glob.glob(pattern)
    html_path = matches[0] if matches else None
    return report, html_path


def get_cache_info(ticker: str) -> dict | None:
    """
    Check if a recent analysis JSON exists for this ticker.
    Returns dict with age_hours and html_path if < 24h old, else None.
    """
    import json as _json
    cache_file = f"data/analyses/{ticker}_latest.json"
    if not os.path.exists(cache_file):
        return None
    age_hours = (datetime.now().timestamp() - os.path.getmtime(cache_file)) / 3600
    if age_hours >= 24:
        return None
    # Find the most recent HTML report for this ticker
    saved = get_saved_reports(ticker)
    html_path = saved[0][1] if saved else None
    try:
        with open(cache_file, encoding="utf-8") as f:
            data = _json.load(f)
        return {
            "age_hours": age_hours,
            "html_path": html_path,
            "verdict": data.get("verdict", "?"),
            "score": data.get("composite_score", "?"),
        }
    except Exception:
        return None


def _render_html_report(html_path: str, header_msg: str = "", header_type: str = "info") -> None:
    """Load and render an HTML report file with an optional header banner."""
    if not html_path or not os.path.exists(html_path):
        st.warning("HTML report file not found. Check the `reports/` directory.")
        return
    if header_msg:
        getattr(st, header_type)(header_msg)
    with open(html_path, encoding="utf-8") as f:
        html_content = f.read()
    components.html(html_content, height=4200, scrolling=True)


# ── Sidebar — Favorites ────────────────────────────────────────────
render_sidebar_user_box()

with st.sidebar:
    # ── API Keys (Bring Your Own) ──────────────────────────────────────
    #
    # Saved on the account, not just the session: the same keys are used
    # by the web app, and a session-only key had to be re-pasted on every
    # rerun. A blank box means "leave the saved key alone".
    _saved_keys = _api_keys_for(_USER_ID)
    st.session_state["_uid"] = _USER_ID

    _deployer = {
        "groq": bool(_DEPLOYER_GROQ_KEY),
        "gemini": bool(_DEPLOYER_GEMINI_KEY),
        "anthropic": bool(_DEPLOYER_ANTHROPIC_KEY),
    }
    _keys_needed = not (
        any(_deployer.values()) or any(_saved_keys.values())
    )

    def _save_keys() -> None:
        """Persist whatever was typed; blanks keep the stored value."""
        try:
            _invalidate_account()
            auth_db.set_api_keys(
                _USER_ID,
                anthropic_key=st.session_state.get("user_anthropic_key", "").strip()
                or _saved_keys["anthropic_key"],
                groq_key=st.session_state.get("user_groq_key", "").strip()
                or _saved_keys["groq_key"],
                gemini_key=st.session_state.get("user_gemini_key", "").strip()
                or _saved_keys["gemini_key"],
            )
        except ValueError as exc:
            st.error(str(exc))
        _apply_user_keys(_USER_ID)

    with st.expander("🔑 API Keys", expanded=_keys_needed):
        st.caption(
            "Paste your own keys to draw on your own quota instead of the "
            "deployer's. Saved to your account, so the web app uses them too. "
            "Leave a box blank to keep the key already saved."
        )

        for _label, _field, _placeholder, _help, _stored_key, _dep_key, _note in (
            ("Groq API Key (free)", "user_groq_key", "gsk_...",
             "Free key at https://console.groq.com/keys",
             "groq_key", "groq", "free tier"),
            ("Gemini API Key (free)", "user_gemini_key", "AIza...",
             "Free key at https://aistudio.google.com/apikey",
             "gemini_key", "gemini", "free tier"),
            ("Anthropic API Key (paid)", "user_anthropic_key", "sk-ant-api03-...",
             "Get one at https://console.anthropic.com/settings/keys",
             "anthropic_key", "anthropic", "your account is charged"),
        ):
            if _saved_keys[_stored_key]:
                st.success(f"{_label.split(' API')[0]}: using **your** key (…{_saved_keys[_stored_key][-4:]}).")
            elif _deployer[_dep_key]:
                st.info(f"{_label.split(' API')[0]}: using the deployer's key ({_note}).")
            else:
                st.warning(f"{_label.split(' API')[0]}: no key — this provider will fail.")

            st.text_input(
                _label,
                key=_field,
                type="password",
                placeholder=_placeholder,
                help=_help,
                on_change=_save_keys,
            )

    # ── Telegram alerts (per-user, saved in DB) ────────────────────
    _tg_token_saved, _tg_chat_saved = _telegram_for(_USER_ID)
    _tg_configured = bool(_tg_token_saved and _tg_chat_saved)
    with st.expander(
        "📱 Telegram Alerts" + (" ✅" if _tg_configured else ""),
        expanded=not _tg_configured,
    ):
        if _tg_configured:
            st.success(
                f"Alerts go to your private chat "
                f"(`...{_tg_token_saved[-6:]}` → chat `{_tg_chat_saved}`)."
            )
        else:
            st.caption(
                "Paste a bot token + chat id to receive **your own** buy/sell "
                "zone alerts. Stored only on your account."
            )

        st.text_input(
            "Bot token",
            key="tg_bot_token_input",
            type="password",
            value=_tg_token_saved or "",
            placeholder="123456789:ABCdef...",
            help="From @BotFather → /newbot",
        )
        st.text_input(
            "Chat id",
            key="tg_chat_id_input",
            value=_tg_chat_saved or "",
            placeholder="e.g. 123456789",
            help=(
                "Start a chat with your bot, send any message, then open "
                "https://api.telegram.org/bot<TOKEN>/getUpdates and copy "
                "the chat.id value."
            ),
        )

        col_save, col_test, col_clear = st.columns(3)

        if col_save.button("💾 Save", use_container_width=True, key="tg_save_btn"):
            try:
                _invalidate_account()
                auth_db.set_telegram_credentials(
                    _USER_ID,
                    st.session_state.get("tg_bot_token_input", ""),
                    st.session_state.get("tg_chat_id_input", ""),
                )
                st.success("Saved.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

        if col_test.button(
            "🧪 Test",
            use_container_width=True,
            key="tg_test_btn",
            disabled=not (
                st.session_state.get("tg_bot_token_input", "").strip()
                and st.session_state.get("tg_chat_id_input", "").strip()
            ),
        ):
            from alerts.telegram import send_alert as _tg_send
            result = _tg_send(
                f"✅ Beat the ASPP test message for <b>{_USER['username']}</b>",
                token=st.session_state.get("tg_bot_token_input", ""),
                chat_id=st.session_state.get("tg_chat_id_input", ""),
            )
            if result.get("success"):
                st.success("Sent! Check Telegram.")
            else:
                st.error(f"Failed: {result.get('error')}")

        if col_clear.button(
            "🗑 Clear",
            use_container_width=True,
            key="tg_clear_btn",
            disabled=not _tg_configured,
        ):
            auth_db.clear_telegram_credentials(_USER_ID)
            _invalidate_account()
            st.session_state.pop("tg_bot_token_input", None)
            st.session_state.pop("tg_chat_id_input", None)
            st.rerun()

    st.markdown("## ⭐ Favorites")
    favorites = load_favorites()

    # Initialize scanning set in session state
    if "scanning_tickers" not in st.session_state:
        st.session_state["scanning_tickers"] = set()

    if not favorites:
        st.caption("No favorites yet. Add a ticker after running analysis.")
    else:
        for fav in list(favorites):
            saved = get_saved_reports(fav)
            latest_date = saved[0][0] if saved else None
            is_scanning = fav in st.session_state["scanning_tickers"]

            col_btn, col_scan, col_del = st.columns([3, 1, 1])

            if col_btn.button(fav, key=f"fav_{fav}", use_container_width=True):
                st.session_state["selected_ticker"] = fav
                # Deliberately does NOT clear the view any more. Views are
                # kept per ticker, so switching shows that ticker's own
                # report instead of throwing away the one you just ran.
                st.rerun()

            # Toggle scan on/off — green when active, default when off
            scan_label = "✅" if is_scanning else "🔍"
            scan_help = f"Stop scanning {fav}" if is_scanning else f"Scan {fav} for buy/sell zones"
            scan_type = "primary" if is_scanning else "secondary"
            if col_scan.button(scan_label, key=f"scan_{fav}", help=scan_help, type=scan_type):
                if is_scanning:
                    st.session_state["scanning_tickers"].discard(fav)
                    # Remove cached result for this ticker
                    st.session_state.get("scan_results", {}).pop(fav, None)
                else:
                    st.session_state["scanning_tickers"].add(fav)
                    st.session_state["scan_single"] = fav
                st.rerun()

            if latest_date:
                col_btn.caption(f"Last: {latest_date}")

            if col_del.button("✕", key=f"del_{fav}"):
                favorites.remove(fav)
                save_favorites(favorites)
                st.session_state["scanning_tickers"].discard(fav)
                st.rerun()

    # ── Scan All / Stop All ───────────────────────────────────────
    st.divider()
    active_scans = st.session_state["scanning_tickers"]
    if favorites:
        col_scan_all, col_stop_all = st.columns(2)
        with col_scan_all:
            if st.button("🔍 Scan All", use_container_width=True):
                st.session_state["scanning_tickers"] = set(favorites)
                st.session_state["scan_all"] = True
                st.rerun()
        with col_stop_all:
            if st.button("⏹ Stop All", use_container_width=True,
                         disabled=len(active_scans) == 0):
                st.session_state["scanning_tickers"] = set()
                st.session_state.pop("scan_results", None)
                st.rerun()

        # ── Analyze All Favorites → small-card grid ──────────────
        if st.button(
            "📊 Analyze All Favorites",
            use_container_width=True,
            type="primary",
            help=(
                "Runs a fresh multi-agent analysis for every favorite, then "
                "shows a compact grid of cards. Does not render the full HTML "
                "report. Each ticker uses the LLM provider selected on the right."
            ),
        ):
            # The grid takes over the main area. Per-ticker views are left
            # alone so they are still there when you come back to a ticker.
            st.session_state.pop("scan_results", None)
            st.session_state["scanning_tickers"] = set()
            st.session_state["show_favorites_grid"] = True
            st.session_state["fav_grid_run_pending"] = True  # triggers fresh analyses
            st.rerun()

        if st.session_state.get("show_favorites_grid"):
            if st.button("✖ Close grid", use_container_width=True, key="close_fav_grid"):
                st.session_state.pop("show_favorites_grid", None)
                st.session_state.pop("fav_grid_run_pending", None)
                st.session_state.pop("fav_grid_results", None)
                st.rerun()

    if active_scans:
        st.caption(f"Scanning: {', '.join(sorted(active_scans))}")

    st.divider()
    st.markdown("### ℹ️ About")
    st.caption(
        "AI-Powered Stock Evaluator using three parallel agents:\n"
        "Technical · Fundamental · Sentiment"
    )


# ── Main area — two tabs in ONE script run ────────────────────────
#
# These used to be two Streamlit pages. Switching pages tears down one
# script and runs the other from scratch, so the analysis screen lost its
# state every time and both reloaded from zero. As tabs they are part of
# the same run: switching is client-side, with no server round trip, and
# whatever you typed on either screen is still there when you come back.
#
# The cost is that a rerun renders both panes. That is affordable only
# because every read on both sides is cached now (4762ca2, 7410bf9) —
# without that this would be a large regression, not an improvement.
tab_analysis, tab_portfolio = st.tabs(["📈 Analysis", "💼 Portfolio"])

# Filled FIRST, though it is displayed second. The analysis body below
# ends in st.stop() on several paths, and st.stop() halts the entire
# script run — anything not already written would simply never appear.
# Tab order in the UI comes from the labels above, not from fill order.
with tab_portfolio:
    import portfolio_view
    portfolio_view.render(_USER_ID)

# Everything below belongs to the analysis tab. The container is entered
# explicitly instead of with a `with` block so that ~1,100 lines of
# existing top-level code keep their current indentation: indenting them
# would also indent the multi-line strings inside, and four extra spaces
# turns Markdown into a code block.
tab_analysis.__enter__()

st.title("📈 Beat the ASPP")
st.caption("AI-Powered Stock Evaluation · Technical + Fundamental + Sentiment")

# ── Cost Tracker Panel ─────────────────────────────────────────────
# Pure helpers — defined outside fragment so they aren't re-created each tick.
def _cost_color(cost: float) -> str:
    if cost < 0.10:
        return "#2ecc71"
    if cost < 1.00:
        return "#f39c12"
    return "#e74c3c"


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _render_cost_col(label: str, stats: dict, icon: str) -> None:
    cost = stats["cost"]
    color = _cost_color(cost)
    st.markdown(
        f"<div style='text-align:center;padding:6px 0 2px 0'>"
        f"<span style='font-size:1.4rem'>{icon}</span>&nbsp;"
        f"<strong style='font-size:.95rem'>{label}</strong></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div style='text-align:center;margin-bottom:4px'>"
        f"<span style='font-size:1.8rem;font-weight:700;color:{color}'>"
        f"${cost:.4f}</span></div>",
        unsafe_allow_html=True,
    )
    if stats["calls"] == 0:
        st.caption("No API calls recorded")
    else:
        st.caption(
            f"**{stats['calls']}** calls · **{_fmt_tokens(stats['total'])}** tokens  \n"
            f"↑ {_fmt_tokens(stats['input'])} in · ↓ {_fmt_tokens(stats['output'])} out"
        )
        if stats.get("cache_read", 0) or stats.get("cache_write", 0):
            st.caption(
                f"Cache: {_fmt_tokens(stats['cache_read'])} read · "
                f"{_fmt_tokens(stats['cache_write'])} write"
            )


@st.fragment(run_every=5)
def _cost_tracker_panel() -> None:
    """
    Auto-refreshing cost tracker panel.
    st.fragment(run_every=5) re-executes this block every 5 seconds
    independently of the rest of the page — no full-page flicker.
    """
    sess  = _cost_tracker.get_session_stats()
    h24   = _cost_tracker.get_24h_stats()
    total = _cost_tracker.get_total_stats()
    last_run   = st.session_state.get("last_run_cost")
    last_tokens = st.session_state.get("last_run_tokens", {})

    title = (
        f"💰 API Cost Tracker — Session: **${sess['cost']:.4f}**"
        + (f" · Last run: **${last_run:.4f}**" if last_run else "")
    )
    with st.expander(title, expanded=False):
        col_s, col_24, col_tot, col_live = st.columns(4)

        with col_s:
            _render_cost_col("This Session", sess, "🔵")
        with col_24:
            _render_cost_col("Past 24 Hours", h24, "🕐")
        with col_tot:
            _render_cost_col("All Time", total, "📊")

        with col_live:
            st.markdown(
                "<div style='text-align:center;padding:6px 0 2px 0'>"
                "<span style='font-size:1.4rem'>⚡</span>&nbsp;"
                "<strong style='font-size:.95rem'>Last Analysis</strong></div>",
                unsafe_allow_html=True,
            )
            if last_run is not None:
                color = _cost_color(last_run)
                st.markdown(
                    f"<div style='text-align:center;margin-bottom:4px'>"
                    f"<span style='font-size:1.8rem;font-weight:700;color:{color}'>"
                    f"${last_run:.4f}</span></div>",
                    unsafe_allow_html=True,
                )
                if last_tokens:
                    st.caption(
                        f"**{_fmt_tokens(last_tokens.get('total', 0))}** tokens  \n"
                        f"↑ {_fmt_tokens(last_tokens.get('input', 0))} in · "
                        f"↓ {_fmt_tokens(last_tokens.get('output', 0))} out"
                    )
            else:
                st.markdown(
                    "<div style='text-align:center;color:#888;padding:12px 0'>"
                    "Run an analysis to see cost</div>",
                    unsafe_allow_html=True,
                )

        st.caption(
            "Anthropic — Agents: claude-sonnet-5-5 · $2/M in · $10/M out  "
            "· Synthesis: claude-opus-5-5 · $4/M in · $20/M out  "
            "· Groq (openai/gpt-oss-20b) = $0.00  · Ollama = $0.00  "
            "· Prompt caching active on Anthropic (system prompts cached → 90% cheaper on repeat runs)"
        )

        # ── Predicted cost per ticker analysis (by model) ────────────
        st.divider()
        st.markdown("##### 🔮 Estimated Cost per Ticker Analysis")

        est = _cost_tracker.get_per_analysis_estimate()
        avg_in = est["input"]
        avg_out = est["output"]
        avg_cw = est["cache_write"]
        avg_cr = est["cache_read"]

        cost_opus   = predict_analysis_cost(
            "claude-opus-5-5", avg_in, avg_out, avg_cw, avg_cr
        )
        cost_sonnet = predict_analysis_cost(
            "claude-sonnet-5-5", avg_in, avg_out, avg_cw, avg_cr
        )
        cost_haiku  = predict_analysis_cost(
            "claude-haiku-5-5", avg_in, avg_out, avg_cw, avg_cr
        )

        p1, p2, p3, p4, p5 = st.columns(5)
        p1.metric(
            "Current mix",
            f"${est['cost']:.4f}" if est["analyses"] > 0 else "—",
            help="Historical avg (3 Sonnet agents + 1 Opus synthesis + 1 Sonnet parse)",
        )
        p2.metric(
            "All Opus 4.6", f"${cost_opus:.4f}",
            help="$15 in / $75 out per 1M tokens",
        )
        p3.metric(
            "All Sonnet 4.6", f"${cost_sonnet:.4f}",
            help="$3 in / $15 out per 1M tokens",
        )
        p4.metric(
            "All Haiku 4.5", f"${cost_haiku:.4f}",
            help="$0.80 in / $4 out per 1M tokens",
        )
        p5.metric(
            "Groq / Ollama", "$0.0000",
            help="Free — no per-token charge",
        )

        _avg_total = avg_in + avg_out + avg_cw + avg_cr
        if est["analyses"] > 0:
            st.caption(
                f"Based on **{est['analyses']}** past Anthropic analyses "
                f"(~{_avg_total:,} tokens/run). Estimates assume each model would "
                "use the same prompt sizes — actual output length may vary."
            )
        else:
            st.caption(
                f"Showing default estimates — no past Anthropic runs found "
                f"(assumes ~{_avg_total:,} tokens/analysis). "
                "Run one Anthropic analysis to calibrate to your prompts."
            )


_cost_tracker_panel()
st.divider()


# ══════════════════════════════════════════════════════════════════
# ── "Analyze All Favorites" grid ──────────────────────────────────
# ══════════════════════════════════════════════════════════════════

def _verdict_color(verdict: str) -> str:
    v = (verdict or "").upper()
    if "STRONG BUY" in v: return "#1b9e3a"
    if "BUY" in v:        return "#2ecc71"
    if "STRONG SELL" in v:return "#7a1f1f"
    if "SELL" in v:       return "#e74c3c"
    if "HOLD" in v:       return "#9aa0a6"
    return "#9aa0a6"


def _score_color(score: float) -> str:
    if score is None:
        return "#9aa0a6"
    if score >= 7.5: return "#2ecc71"
    if score >= 5.0: return "#f1c40f"
    if score >= 3.0: return "#e67e22"
    return "#e74c3c"


def _format_age(analysis_date_str: str) -> str:
    """Return e.g. '2d ago' / 'just now' for a stored analysis_date."""
    try:
        dt = datetime.strptime(analysis_date_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            dt = datetime.strptime(analysis_date_str[:10], "%Y-%m-%d")
        except ValueError:
            return ""
    delta = datetime.now() - dt
    secs = delta.total_seconds()
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)}m ago"
    if secs < 86400:
        return f"{int(secs // 3600)}h ago"
    return f"{int(secs // 86400)}d ago"


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_card_ohlc(ticker: str):
    """
    ~2 months of daily OHLC for a card's mini candlestick chart.

    Cached hard: this grid draws 23 cards, and an uncached fetch per card
    made "Analyze All Favorites" wait on 23 serial yfinance round trips
    before showing anything.
    """
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period="2mo", interval="1d")
        if hist is None or hist.empty:
            return None
        hist = hist[["Open", "High", "Low", "Close"]].dropna()
        if hist.empty:
            return None
        hist.index = hist.index.tz_localize(None)
        return hist
    except Exception:
        return None


def _card_chart_svg(df) -> str:
    """
    A candlestick thumbnail as inline SVG.

    This was a Plotly chart per card. Plotly is right for the full report,
    but 23 of them meant 23 separate plotly.js instances mounting in the
    page and ~216 KB of figure JSON — that is the redraw you could watch
    crawling down the screen. An SVG is ~4 KB of markup the browser lays
    out in one pass, with no JavaScript at all.

    The trade is hover tooltips, which a 150px-tall thumbnail could not
    show usefully anyway; the full chart in the report keeps Plotly.

    Drawn in viewBox units so it scales to the column width, and font
    sizes are in those same units or they would not scale with it.
    """
    W, H = 300.0, 150.0
    L, R, T, B = 2.0, 40.0, 6.0, 20.0      # right/bottom gutters for labels
    pw, ph = W - L - R, H - T - B

    highs, lows = df["High"].tolist(), df["Low"].tolist()
    opens, closes = df["Open"].tolist(), df["Close"].tolist()
    dates = list(df.index)
    n = len(dates)
    hi, lo = max(highs), min(lows)
    if hi <= lo:
        hi, lo = hi + 1.0, lo - 1.0
    pad = (hi - lo) * 0.06
    hi, lo = hi + pad, lo - pad
    span = hi - lo

    y = lambda v: T + (hi - v) / span * ph
    slot = pw / n
    body = max(1.2, min(slot * 0.62, 7.0))

    up, down = "#1a9e74", "#ef5a5a"
    grid, ink = "rgba(128,128,128,0.28)", "rgba(128,128,128,0.95)"
    out = []

    # Horizontal price grid + right-hand labels.
    for k in range(3):
        v = lo + span * (k + 0.5) / 3
        gy = y(v)
        out.append(f"<line x1='{L:.1f}' y1='{gy:.1f}' x2='{L+pw:.1f}' y2='{gy:.1f}' "
                   f"stroke='{grid}' stroke-width='.6'/>")
        out.append(f"<text x='{L+pw+3:.1f}' y='{gy+3:.1f}' font-size='8' "
                   f"fill='{ink}'>${v:,.0f}</text>")

    # Vertical date grid + labels, at month boundaries where there is one.
    marks, seen = [], set()
    for i, d in enumerate(dates):
        if d.month not in seen:
            seen.add(d.month)
            marks.append((i, d))
    for i, d in marks[-3:]:
        gx = L + slot * (i + 0.5)
        out.append(f"<line x1='{gx:.1f}' y1='{T:.1f}' x2='{gx:.1f}' y2='{T+ph:.1f}' "
                   f"stroke='{grid}' stroke-width='.6' stroke-dasharray='2 2'/>")
        # Centred text near the left edge gets its first characters clipped
        # ("16 Jun" rendered as "Jun"), so hold the label inside the box.
        tx = min(max(gx, 18.0), L + pw - 18.0)
        out.append(f"<text x='{tx:.1f}' y='{H-6:.1f}' font-size='8' fill='{ink}' "
                   f"text-anchor='middle'>{d:%d %b}</text>")

    # Candles: hollow up, filled down — direction survives colourblindness.
    #
    # Grouped by direction so stroke/fill are declared twice rather than
    # once per candle, and wicks become one path per group instead of 41
    # <line> elements. Same picture, roughly half the markup, and 23 of
    # these go into the page at once.
    wick = {True: [], False: []}
    bodies = {True: [], False: []}
    for i in range(n):
        o, c, h, l = opens[i], closes[i], highs[i], lows[i]
        cx = L + slot * (i + 0.5)
        rising = c >= o
        wick[rising].append(f"M{cx:.1f} {y(h):.1f}V{y(l):.1f}")
        top, bot = y(max(o, c)), y(min(o, c))
        bodies[rising].append(
            f"<rect x='{cx-body/2:.1f}' y='{top:.1f}' width='{body:.1f}' "
            f"height='{max(bot-top, 0.8):.1f}'/>"
        )
    for rising in (True, False):
        if not bodies[rising]:
            continue
        col = up if rising else down
        out.append(
            f"<g stroke='{col}' stroke-width='.7' "
            f"fill='{'none' if rising else col}'>"
            f"<path d='{''.join(wick[rising])}' fill='none'/>"
            + "".join(bodies[rising]) + "</g>"
        )

    return (f"<svg viewBox='0 0 {W:.0f} {H:.0f}' width='100%' "
            f"style='display:block;height:auto' "
            f"preserveAspectRatio='xMidYMid meet' aria-hidden='true'>"
            + "".join(out) + "</svg>")


def _render_card_chart(ticker: str) -> None:
    """A small candlestick chart with a date and price grid."""
    df = _fetch_card_ohlc(ticker)
    if df is None or len(df) < 2:
        st.caption("📉 no chart data")
        return
    st.markdown(_card_chart_svg(df), unsafe_allow_html=True)


def _two_sentence_summary(text: str) -> str:
    """
    The first two sentences of the analyst thesis.

    Split only where a period is followed by whitespace AND a capital, so
    a price ("$255.67") never ends a sentence.

    Corporate abbreviations need separate handling: "Amazon.com, Inc.
    (AMZN) is in a strong uptrend." is ONE sentence, but the period after
    "Inc." is followed by "(", so a naive split spent both slots on it and
    the card showed half the summary it should have.
    """
    import re
    clean = " ".join((text or "").split())
    if not clean:
        return ""

    # Mask the period inside known abbreviations, split, then restore.
    # Python's re needs fixed-width lookbehind, so alternation of
    # different-length abbreviations cannot be expressed as one.
    abbrevs = ("Inc", "Corp", "Ltd", "Co", "plc", "PLC", "LLC", "L.P", "S.A",
               "N.V", "U.S", "Jr", "Sr", "St", "Mr", "Ms", "Dr", "vs", "etc",
               "e.g", "i.e", "approx", "No")
    SENTINEL = "\x00"
    masked = clean
    for a in abbrevs:
        masked = masked.replace(f"{a}.", f"{a}{SENTINEL}")

    parts = [x.replace(SENTINEL, ".")
             for x in re.split(r"(?<=[.!?])\s+(?=[A-Z(\"'])", masked)]
    out = " ".join(parts[:2]).strip()
    # A thesis written as one long sentence would otherwise fill the card.
    # Cut back to the last space so it never ends mid-word ("weighing o…").
    if len(out) > 260:
        cut = out[:257]
        space = cut.rfind(" ")
        if space > 200:          # only if a word boundary is reasonably near
            cut = cut[:space]
        out = cut.rstrip(" ,;:.") + "…"
    return out


def _render_favorite_card(ticker: str, payload: dict | None) -> None:
    """One card. payload is the dict from analysis_store.load_analysis or None."""
    final = (payload or {}).get("final", {}) if payload else {}
    error = (payload or {}).get("__error__") if payload else None
    # The symbol alone is hard to read across 23 cards — BE, HIT and ONDS
    # mean little at a glance. The web grid already shows the name; this
    # is the same information for the Streamlit grid.
    company = (final.get("company_name")
               or (payload or {}).get("fundamental", {}).get("company_name")
               or "") if payload else ""
    # For BTCUSD and DEMO the "name" is just the symbol again; repeating it
    # under the heading is noise, not information.
    if company.strip().upper() == ticker.strip().upper():
        company = ""

    verdict = final.get("verdict") or ""
    composite = final.get("composite_score")
    tech_s = final.get("technical_score")
    fund_s = final.get("fundamental_score")
    sent_s = final.get("sentiment_score")
    current = final.get("current_price")
    target = final.get("price_target") or "—"
    age_str = _format_age((payload or {}).get("analysis_date", "")) if payload else ""

    # Streamlit's own theme variables, not fixed hex. This card was
    # written in dark-theme colours (#fff ticker, #eee price, #222 bar
    # tracks) but the app runs on the default LIGHT theme — the ticker was
    # white text on a white card, which is why it could not be read.
    ink = "var(--text-color)"
    muted = "rgba(128,128,128,0.95)"      # legible on either surface
    track = "rgba(128,128,128,0.22)"

    badge = ""
    if verdict:
        badge = (f"<span style='background:{_verdict_color(verdict)};color:#fff;"
                 f"border-radius:5px;padding:3px 9px;font-weight:700;"
                 f"font-size:.7rem;letter-spacing:.04em;white-space:nowrap'>"
                 f"{html.escape(verdict)}</span>")

    # Ticker and verdict share a row: the two facts you scan for first,
    # side by side instead of stacked with the chart between them.
    st.markdown(
        f"<div style='display:flex;align-items:center;justify-content:space-between;"
        f"gap:8px'>"
        f"<span style='font-size:1.6rem;font-weight:800;letter-spacing:-.02em;"
        f"color:{ink};line-height:1.1'>{ticker}</span>{badge}</div>",
        unsafe_allow_html=True,
    )
    if company:
        # Escaped: names carry ampersands ("Kratos Defense & Security"),
        # which would otherwise break the surrounding markup.
        st.markdown(
            f"<div style='font-size:.74rem;color:{muted};margin:1px 0 2px;"
            f"white-space:nowrap;overflow:hidden;text-overflow:ellipsis' "
            f"title='{html.escape(company, quote=True)}'>"
            f"{html.escape(company)}</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

    _render_card_chart(ticker)

    if error:
        st.error(f"❌ {error}", icon="⚠️")
        return

    if not payload or not final:
        st.caption("No analysis yet — press **📊 Analyze All Favorites** in the sidebar.")
        return

    # Score, then price, on one line each — the number large enough to read
    # across the grid, the scale small enough not to compete with it.
    if isinstance(composite, (int, float)):
        cc = _score_color(composite)
        price_str = f"${current:,.2f}" if isinstance(current, (int, float)) else "—"
        st.markdown(
            f"<div style='display:flex;align-items:baseline;justify-content:space-between;"
            f"margin:2px 0 6px'>"
            f"<span><span style='font-size:1.75rem;font-weight:800;color:{cc};"
            f"line-height:1'>{composite:.1f}</span>"
            f"<span style='color:{muted};font-size:.75rem'> / 10</span></span>"
            f"<span style='font-size:1rem;font-weight:700;color:{ink}'>{price_str}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    # Sub-score mini bars
    def _bar(label: str, val):
        if not isinstance(val, (int, float)):
            return
        pct = max(0.0, min(1.0, val / 10.0)) * 100
        col = _score_color(val)
        st.markdown(
            f"<div style='font-size:.68rem;color:{muted};display:flex;"
            f"justify-content:space-between;margin-bottom:1px'>"
            f"<span>{label}</span><span>{val:.1f}</span></div>"
            f"<div style='background:{track};height:4px;border-radius:2px;"
            f"margin-bottom:5px;overflow:hidden'>"
            f"<div style='width:{pct:.0f}%;background:{col};height:4px;"
            f"border-radius:2px'></div></div>",
            unsafe_allow_html=True,
        )

    _bar("Tech",  tech_s)
    _bar("Fund",  fund_s)
    _bar("Sent",  sent_s)

    if target and target != "—":
        st.markdown(
            f"<div style='font-size:.72rem;color:{muted};margin-top:2px'>"
            f"Target: {html.escape(str(target))}</div>",
            unsafe_allow_html=True,
        )

    # Two-sentence read on where the stock actually stands. The scores say
    # how good it is; this says why.
    thesis = _two_sentence_summary(final.get("analyst_thesis") or "")
    if thesis:
        st.markdown(
            f"<div style='margin-top:8px;padding-top:7px;"
            f"border-top:1px solid {track};font-size:.75rem;line-height:1.45;"
            f"color:{ink};opacity:.86'>{html.escape(thesis)}</div>",
            unsafe_allow_html=True,
        )

    if age_str:
        st.caption(f"⏱ {age_str}")


@st.cache_data(ttl=120, show_spinner=False)
def _grid_payloads(tickers: tuple[str, ...]) -> dict:
    """
    Every card's analysis in one query, cached across reruns.

    Streamlit re-executes the whole script on every click, so anything
    read here is re-read on every interaction. This used to be one
    load_analysis per card: 23 sequential round trips to a remote
    database, ~63 seconds, on every single click.

    Takes a tuple because cache keys must be hashable. Cleared explicitly
    after a scan writes new results — see _run_analyses_for_grid.
    """
    from analysis_store import load_analyses
    return load_analyses(list(tickers))


def _render_favorites_grid(fav_tickers: list[str]) -> None:
    """Lay out the favorites as a responsive 3-column grid of cards."""
    st.markdown("### 📊 Favorites — Analysis Grid")
    if not fav_tickers:
        st.info("No favorites yet. Add some tickers from the main analyzer.")
        return

    payloads = _grid_payloads(tuple(fav_tickers))

    # Same ordering as the web grid: latest-analysed first, alphabetical
    # within a batch, never-analysed last.
    fav_tickers = sorted(fav_tickers)
    fav_tickers = sorted(
        fav_tickers,
        key=lambda t: (payloads.get(t) or {}).get("analysis_date") or "",
        reverse=True,
    )

    cols_per_row = 3
    for row_start in range(0, len(fav_tickers), cols_per_row):
        row = fav_tickers[row_start:row_start + cols_per_row]
        cols = st.columns(cols_per_row, gap="small")
        for col, tkr in zip(cols, row):
            with col:
                with st.container(border=True):
                    payload = payloads.get(tkr)
                    # Inject any per-ticker analysis error captured during the run.
                    err_map = st.session_state.get("fav_grid_errors", {}) or {}
                    if tkr in err_map and not payload:
                        payload = {"__error__": err_map[tkr]}
                    _render_favorite_card(tkr, payload)
        # Padding for short last rows so the grid keeps even width
        for col in cols[len(row):]:
            with col:
                st.empty()


def _run_analyses_for_grid(fav_tickers: list[str], provider: str, model: str) -> None:
    """
    Sequentially run a fresh multi-agent analysis for every favorite ticker.
    Saves results via analysis_store (handled inside orchestrator) so the
    grid renderer just reads them back.
    """
    if not fav_tickers:
        return

    # Pre-flight: provider key check.
    if provider == "api" and not os.environ.get("ANTHROPIC_API_KEY"):
        st.error("No Anthropic API key set — pick Groq, or paste a key in 🔑 API Keys.")
        return
    if provider == "groq" and not os.environ.get("GROQ_API_KEY"):
        st.error("No Groq API key set — paste one in 🔑 API Keys (free at console.groq.com).")
        return

    errors: dict[str, str] = {}
    provider_label = {"api": "Anthropic", "groq": "Groq", "ollama": "Ollama"}.get(provider, provider)

    with st.status(
        f"Analyzing {len(fav_tickers)} favorites with {provider_label}…",
        expanded=True,
    ) as status:
        bar = st.progress(0.0, text="Starting…")

        def _cb(level: str, message: str) -> None:
            if level in ("rate_limit", "warn"):
                st.warning(message)
            elif level in ("error", "auth", "connection"):
                st.error(message)
            else:
                st.write(message)

        for i, tkr in enumerate(fav_tickers):
            bar.progress(i / len(fav_tickers), text=f"Analyzing {tkr} ({i+1}/{len(fav_tickers)})…")
            try:
                run_analysis_cached(
                    tkr, provider, model,
                    progress_callback=_cb,
                    base_url=st.session_state.get("last_used_base_url"),
                )
                st.write(f"✅ {tkr} done")
            except Exception as e:
                errors[tkr] = f"{type(e).__name__}: {e}"
                st.error(f"❌ {tkr}: {type(e).__name__}: {e}")

        bar.progress(1.0, text="Done.")
        status.update(
            label=(
                f"Done — {len(fav_tickers) - len(errors)} succeeded, "
                f"{len(errors)} failed."
            ),
            state="complete",
        )

    # New analyses were just written — the cached payloads are stale.
    _grid_payloads.clear()
    st.session_state["fav_grid_errors"] = errors


# ── Model picker with live status ─────────────────────────────────
#
# One list for both apps lives in services/model_catalog.py; the dots
# come from a cached check against the provider with the key a run would
# actually use. A missing or rejected key gets a key box right here
# instead of a trip to the sidebar.
_PROVIDER_KEY = {
    "groq": ("groq_key", _DEPLOYER_GROQ_KEY, "Groq", "https://console.groq.com/keys", "gsk_..."),
    "gemini": ("gemini_key", _DEPLOYER_GEMINI_KEY, "Gemini", "https://aistudio.google.com/apikey", "AIza..."),
    "api": ("anthropic_key", _DEPLOYER_ANTHROPIC_KEY, "Anthropic",
            "https://console.anthropic.com/settings/keys", "sk-ant-..."),
}


def _inline_key_form(provider: str, rejected: str = "") -> None:
    """Key box + Save & check, for a provider that has no usable key."""
    from services import model_catalog as mc

    field, _dep, label, url, ph = _PROVIDER_KEY[provider]
    if rejected:
        st.error(rejected, icon="🔑")
    typed = st.text_input(
        f"**{label} API key**", type="password", placeholder=ph,
        key=f"inline_key_{provider}",
        help=f"Get one at {url}. Checked with {label} before saving, at no cost.",
    )
    if st.button("Save & check", key=f"inline_key_save_{provider}",
                 disabled=not typed.strip(), use_container_width=True):
        key = typed.strip()
        mc.forget(provider, key)
        live, err = mc.live_models(provider, key)
        if err.startswith("rejected:"):
            st.error(err.removeprefix("rejected: ") + " Check you copied the whole key.")
            return
        if live is None:
            st.warning(err or "Could not reach the provider to check the key.")
            return
        saved = dict(_api_keys_for(_USER_ID))
        saved[field] = key
        try:
            auth_db.set_api_keys(_USER_ID, **saved)
        except ValueError as e:
            st.error(str(e))
            return
        _invalidate_account()
        _apply_user_keys(_USER_ID)
        st.rerun()
    st.caption(f"[Get a key ↗]({url})")


def _claude_balance() -> None:
    """Credit left on the Anthropic account, counted down from what the user typed."""
    from cost_tracker import balance_left

    b = balance_left(_USER_ID)
    if b and b["left"] is not None:
        st.metric(
            "Credit left", f"~${b['left']:,.2f}",
            help=(f"${b['set']:,.2f} entered {b['set_at'][:10]}, minus "
                  f"${b['spent']:,.2f} of Claude runs recorded since. Spend with "
                  "this key outside the app is not counted."),
        )
        if b["left"] <= 0:
            st.error("Probably out of credit — top up, then update the balance.")
    with st.popover("Update balance" if b else "💳 Track credit left", use_container_width=True):
        st.caption(
            "Anthropic does not let an API key read its balance. Copy it from "
            "[console billing ↗](https://console.anthropic.com/settings/billing) — "
            "each Claude run here is then subtracted."
        )
        amt = st.number_input("Balance now ($)", min_value=0.0, step=1.0,
                              value=float(b["left"]) if b and b["left"] is not None else 0.0,
                              format="%.2f", key="claude_balance_input")
        c1, c2 = st.columns(2)
        if c1.button("Save", key="claude_balance_save", use_container_width=True):
            auth_db.set_anthropic_balance(_USER_ID, amt)
            st.rerun()
        if b and c2.button("Stop tracking", key="claude_balance_clear", use_container_width=True):
            auth_db.set_anthropic_balance(_USER_ID, None)
            st.rerun()


def _status_model_picker(provider: str, title: str) -> str | None:
    """Selectbox with a status dot per model; None when there is no usable key."""
    from services import model_catalog as mc

    field, deployer, label, _url, _ph = _PROVIDER_KEY[provider]
    key = _api_keys_for(_USER_ID)[field] or deployer
    info = mc.statuses_for({provider: key})[provider]
    if info["key_state"] in ("missing", "rejected"):
        _inline_key_form(
            provider,
            rejected=(f"{label} rejected the saved key — paste a new one."
                      if info["key_state"] == "rejected" else ""),
        )
        return None

    models = info["models"]
    by_id = {m["id"]: m for m in models}
    usable = [m["id"] for m in models if m["status"] not in ("unavailable", "nokey")]
    if provider == "api":
        # Both run on every analysis — show their health, nothing to choose.
        st.markdown(f"**{title}**")
        roles = {"claude-opus-5-5": "synthesis", "claude-sonnet-5-5": "agents"}
        for m in models:
            st.caption(f"{mc.DOT[m['status']]} `{m['id']}` · {roles.get(m['id'], '')}"
                       + (f" — {m['detail']}" if m["status"] != "available" else ""))
        return None
    choice = st.selectbox(
        f"**{title}**",
        options=[m["id"] for m in models],
        index=[m["id"] for m in models].index(usable[0]) if usable else 0,
        format_func=lambda i: f"{mc.DOT[by_id[i]['status']]} {i}",
        help="🟢 ready · 🟡 deprecated · 🔴 unavailable · ⚪ not checked",
        key=f"model_pick_{provider}",
    )
    picked = by_id[choice]
    if picked["status"] == "unavailable":
        st.error(picked["detail"], icon="🔴")
    elif picked["status"] == "deprecated":
        st.warning(picked["detail"], icon="🟡")
    elif picked["status"] == "unknown":
        st.caption(f"⚪ {picked['detail']}")
    return choice


# ── Gate: if the grid is requested, render it and skip the rest ───
if st.session_state.get("show_favorites_grid"):
    _favs = load_favorites()
    # Use whatever provider+model the picker last persisted, or sensible
    # free-tier defaults on the very first render.
    _grid_provider = st.session_state.get("last_used_provider") or "groq"
    _grid_model = (
        st.session_state.get("last_used_model")
        or ("openai/gpt-oss-20b" if _grid_provider == "groq" else "llama3.2")
    )
    if st.session_state.pop("fav_grid_run_pending", False):
        _run_analyses_for_grid(_favs, provider=_grid_provider, model=_grid_model)
    _render_favorites_grid(_favs)
    st.divider()
    _provider_label = {
        "groq": "Groq (free)",
        "api": "Anthropic (paid)",
        "ollama": "Ollama (local)",
    }.get(_grid_provider, _grid_provider)
    st.caption(
        f"Last run used **{_provider_label} / {_grid_model}**. "
        "Re-press **📊 Analyze All Favorites** in the sidebar to run a fresh pass."
    )
    st.stop()

# ── Input row ──────────────────────────────────────────────────────
col1, col2, col3 = st.columns([2, 2, 1])

with col1:
    default_ticker = st.session_state.get("selected_ticker", "")
    ticker_raw = st.text_input(
        "**Stock Ticker**",
        value=default_ticker,
        placeholder="e.g. AAPL, MSFT, DRS, NVDA",
        help="Enter any US stock symbol listed on Yahoo Finance",
    )
    ticker = ticker_raw.upper().strip()

with col2:
    provider_choice = st.radio(
        "**LLM Provider**",
        [
            "🟡 Groq API (free)",
            "🟣 Gemini API (free)",
            "🔵 Anthropic API (paid)",
            "🟠 Local server (free)",
            "🟢 Local Ollama (free)",
        ],
        horizontal=True,
        help=(
            "Groq / Gemini: free tiers, need a key  |  "
            "Anthropic: highest quality, paid  |  "
            "Local server: any OpenAI-compatible app you run yourself "
            "(Bionic, LM Studio, llama.cpp)  |  "
            "Ollama: free local, requires Ollama running"
        ),
    )
    provider = {
        "🟡": "groq", "🟣": "gemini", "🔵": "api",
        "🟠": "local", "🟢": "ollama",
    }[provider_choice[0]]

with col3:
    if provider == "ollama":
        from llm_client import get_available_ollama_models
        available_models = get_available_ollama_models()
        if available_models:
            ollama_model = st.selectbox(
                "**Ollama Model**",
                options=available_models,
                help="Models currently pulled in Ollama. To add more: ollama pull <model>",
            )
        else:
            st.warning("Ollama not running or no models pulled.", icon="⚠️")
            ollama_model = st.text_input(
                "**Ollama Model**",
                value="llama3.2",
                help="Start Ollama and pull a model: ollama pull llama3.2",
            )
    elif provider == "local":
        # Endpoint and model are stored on the account, so the same
        # settings are used here and in the web app.
        _local = _local_llm_for(_USER_ID)
        local_url = st.text_input(
            "**Endpoint**",
            value=_local["base_url"] or "http://localhost:1234/v1",
            help="Your server's OpenAI-compatible URL, including /v1",
            key="local_llm_url",
        )
        # Ask the server what it has loaded rather than making the user
        # type an id that has to match its spelling exactly. Falls back
        # to a free-text box when the endpoint cannot be read, so a
        # sleeping server never locks the model out of reach.
        _detected = _local_models_for((local_url or "").strip())
        if _detected:
            _saved = _local["model"]
            ollama_model = st.selectbox(
                "**Model**",
                options=_detected,
                index=_detected.index(_saved) if _saved in _detected else 0,
                help="Models your server reports at /v1/models",
                key="local_llm_model_pick",
            )
        else:
            ollama_model = st.text_input(
                "**Model**",
                value=_local["model"] or "qwen3.5",
                help=(
                    "The server did not answer, so this is not checked — "
                    "type the id exactly as it reports it at /v1/models"
                ),
                key="local_llm_model",
            )
        if (local_url or "").strip() != (_local["base_url"] or "") or \
           (ollama_model or "").strip() != (_local["model"] or ""):
            try:
                auth_db.set_local_llm(_USER_ID, local_url, ollama_model)
                _invalidate_account()
            except ValueError as e:
                st.error(str(e))

    elif provider == "gemini":
        ollama_model = _status_model_picker("gemini", "Gemini Model") or "gemini-3.8-flash"

    elif provider == "groq":
        ollama_model = _status_model_picker("groq", "Groq Model") or "openai/gpt-oss-120b"

    elif provider == "api":
        _status_model_picker("api", "Claude models")
        _claude_balance()
        ollama_model = "llama3.2"   # unused: the Claude pipeline fixes its models
    else:
        ollama_model = "llama3.2"

# Persist the picker selection so the sidebar "Analyze All Favorites" button
# (which fires before the picker on the next rerun) can use it.
st.session_state["last_used_provider"] = provider
st.session_state["last_used_model"] = ollama_model
st.session_state["last_used_base_url"] = (
    st.session_state.get("local_llm_url") if provider == "local" else None
)

# ── Action buttons ─────────────────────────────────────────────────
# Detect saved reports for the current ticker so we can show the View button.
saved_reports = get_saved_reports(ticker) if ticker else []
latest_date, latest_path = (saved_reports[0] if saved_reports else (None, None))

col_run, col_view, col_fav, col_spacer = st.columns([1, 1, 1, 1])

with col_run:
    run_clicked = st.button(
        "🚀 Run Analysis",
        type="primary",
        disabled=not ticker,
        use_container_width=True,
    )

with col_view:
    view_clicked = False
    if ticker and latest_date:
        view_clicked = st.button(
            f"📂 View {latest_date}",
            use_container_width=True,
            help=f"Display the saved analysis from {latest_date} without re-running",
        )

with col_fav:
    if ticker:
        favorites = load_favorites()
        already_saved = ticker in favorites
        label = "✅ In Favorites" if already_saved else "⭐ Add to Favorites"
        if st.button(label, disabled=already_saved, use_container_width=True):
            favorites.append(ticker)
            save_favorites(favorites)
            st.success(f"{ticker} added to favorites!")
            st.rerun()

# ── The report on screen, remembered PER TICKER ───────────────────
#
# This used to be a single slot that was emptied whenever the ticker
# changed, so analysing one ticker and clicking another threw the result
# away. Keyed by ticker, each one keeps its own last view and switching
# back brings it straight up.
_views: dict = st.session_state.setdefault("view_by_ticker", {})
pinned = _views.get(ticker)

# ── "View latest" button pressed — pin it for this ticker ─────────
if view_clicked and latest_path:
    pinned = {"ticker": ticker, "date": latest_date, "html_path": latest_path}
    _views[ticker] = pinned

# ── Show pinned cached report (persists across reruns) ────────────
if pinned and not run_clicked:
    if pinned.get("verdict"):
        _icon = {"STRONG BUY": "🟢", "BUY": "🟩", "HOLD": "🟡",
                 "SELL": "🟠", "STRONG SELL": "🔴"}.get(pinned["verdict"], "⚪")
        st.success(
            f"{_icon} **{pinned['verdict']}** &nbsp;|&nbsp; "
            f"Score: **{pinned['composite_score']:.1f}/10** &nbsp;|&nbsp; "
            f"Confidence: **{pinned['confidence_pct']:.0f}%** &nbsp;|&nbsp; "
            f"Horizon: **{pinned['time_horizon']}**"
        )
    st.info(
        f"📂 Showing saved analysis for **{pinned['ticker']}** "
        f"from **{pinned['date']}**. "
        f"Click **🚀 Run Analysis** to generate a fresh report."
    )
    # List all saved dates for this ticker as a quick selector
    if len(saved_reports) > 1:
        date_options = [d for d, _ in saved_reports]
        chosen_date = st.selectbox(
            "Switch to another saved analysis:",
            options=date_options,
            index=date_options.index(pinned["date"]) if pinned["date"] in date_options else 0,
            key="date_selector",
        )
        if chosen_date != pinned["date"]:
            chosen_path = next(p for d, p in saved_reports if d == chosen_date)
            _views[ticker] = {
                "ticker": ticker,
                "date": chosen_date,
                "html_path": chosen_path,
            }
            st.rerun()

    _render_html_report(pinned["html_path"])
    st.stop()

# ── Scan — results display ────────────────────────────────────────
# A scan triggers when: a single ticker button was just pressed, scan-all
# was pressed, or there are already active scanning tickers to show results for.
_scan_single = st.session_state.pop("scan_single", None)
_scan_all = st.session_state.pop("scan_all", False)
_active_scans = st.session_state.get("scanning_tickers", set())

# Determine which tickers to scan right now
_tickers_to_scan = set()
if _scan_single:
    _tickers_to_scan.add(_scan_single)
if _scan_all:
    _tickers_to_scan = set(_active_scans)
elif _active_scans and not _scan_single:
    # Show persisted results for all active scans on every rerun
    _tickers_to_scan = set(_active_scans)

if _tickers_to_scan:
    from scanner import scan_ticker, is_trading_hours, create_demo_analysis
    from alerts.telegram import is_configured as telegram_configured, send_zone_alert
    from analysis_store import get_analysis_age_days

    # Check trading hours
    is_open, market_status = is_trading_hours()
    if not is_open:
        st.warning(f"Market is closed: {market_status}. Prices may be stale.")
    else:
        st.info(f"Market status: {market_status}")

    # Ensure DEMO analysis exists
    if "DEMO" in _tickers_to_scan and get_analysis_age_days("DEMO") is None:
        create_demo_analysis()

    # Run scan for each active ticker
    is_fresh_scan = bool(_scan_single or _scan_all)
    if is_fresh_scan:
        scan_label = (
            f"Scanning {_scan_single}..." if _scan_single
            else f"Scanning {len(_tickers_to_scan)} tickers..."
        )
        with st.status(scan_label, expanded=True) as scan_status:
            results = [scan_ticker(t, auto_refresh=True) for t in sorted(_tickers_to_scan)]
            scan_status.update(label="Scan complete", state="complete")
        # Cache results so they persist across reruns without re-fetching
        st.session_state["scan_results"] = {r.ticker: r for r in results}
    else:
        # Re-display cached results for active tickers
        cached = st.session_state.get("scan_results", {})
        results = [cached[t] for t in sorted(_tickers_to_scan) if t in cached]
        # Scan any tickers that don't have cached results yet
        missing = sorted(_tickers_to_scan - set(cached.keys()))
        if missing:
            with st.status(f"Scanning {', '.join(missing)}...", expanded=True) as scan_status:
                for t in missing:
                    if t == "DEMO" and get_analysis_age_days("DEMO") is None:
                        create_demo_analysis()
                    r = scan_ticker(t, auto_refresh=True)
                    results.append(r)
                    st.session_state.setdefault("scan_results", {})[t] = r
                scan_status.update(label="Scan complete", state="complete")

    if not results:
        st.info("No scan results. Click 🔍 on a ticker to start scanning.")
    else:
        # ── Results display ───────────────────────────────────────
        st.markdown(f"### 🔍 Scanner — {len(results)} ticker(s)")

        alerts_triggered = []

        for r in results:
            if r.error:
                st.warning(f"**{r.ticker}**: {r.error}")
                continue

            # Zone status badge
            if r.below_support:
                status_icon, status_text = "🔴", "BELOW SUPPORT"
            elif r.in_buy_zone:
                status_icon, status_text = "🟢", "IN BUY ZONE"
            elif r.above_resistance:
                status_icon, status_text = "🟣", "ABOVE RESISTANCE"
            elif r.in_sell_zone:
                status_icon, status_text = "🟡", "IN SELL ZONE"
            else:
                status_icon, status_text = "⚪", "Between zones"

            col_a, col_b, col_c, col_d = st.columns([2, 2, 2, 2])

            col_a.metric(
                r.ticker,
                f"${r.current_price:.2f}",
                delta=f"{status_icon} {status_text}",
                delta_color="off",
            )

            if r.primary_support:
                col_b.metric(
                    "Buy Zone (Support)",
                    f"${r.primary_support:.2f}",
                    delta=f"{r.distance_to_support_pct:+.1f}%",
                    delta_color="inverse",
                )
            else:
                col_b.metric("Buy Zone", "N/A")

            if r.primary_resistance:
                col_c.metric(
                    "Sell Zone (Resistance)",
                    f"${r.primary_resistance:.2f}",
                    delta=f"{r.distance_to_resistance_pct:+.1f}%",
                    delta_color="normal",
                )
            else:
                col_c.metric("Sell Zone", "N/A")

            col_d.metric("Verdict", r.verdict or "N/A")

            details = []
            if r.composite_score:
                details.append(f"Score: **{r.composite_score:.1f}/10**")
            if r.price_target:
                details.append(f"Target: **{r.price_target}**")
            if r.analysis_refreshed:
                details.append("🔄 *Analysis refreshed*")
            if details:
                st.caption(" · ".join(details))

            if r.has_alert:
                alerts_triggered.append(r)

            st.divider()

        # ── Alert summary + Telegram ──────────────────────────────
        if alerts_triggered:
            buy_hits = [r for r in alerts_triggered if r.in_buy_zone or r.below_support]
            sell_hits = [r for r in alerts_triggered if r.in_sell_zone or r.above_resistance]

            if buy_hits:
                st.success(f"**BUY ZONE: {', '.join(r.ticker for r in buy_hits)}**")
            if sell_hits:
                st.error(f"**SELL ZONE: {', '.join(r.ticker for r in sell_hits)}**")

            # Send Telegram alerts only when price FIRST enters the zone (state change).
            # Uses persisted alert_state.json — avoids repeated messages on every scan.
            if is_fresh_scan:
                _tg_tok, _tg_cid = auth_db.get_telegram_credentials(_USER_ID)
                if telegram_configured(token=_tg_tok, chat_id=_tg_cid):
                    from scanner import check_and_update_zone_state
                    # Update state for all scanned tickers (tracks zone exits too)
                    for r in results:
                        if r.error:
                            continue
                        if r.has_alert:
                            if check_and_update_zone_state(r.ticker, r.zone_status):
                                tg_result = send_zone_alert(r, token=_tg_tok, chat_id=_tg_cid)
                                if tg_result["success"]:
                                    st.success(f"✅ Telegram alert sent for **{r.ticker}** ({r.zone_status})")
                                else:
                                    st.warning(f"Telegram failed for {r.ticker}: {tg_result['error']}")
                            else:
                                st.caption(f"📵 {r.ticker}: already in {r.zone_status} — no repeat alert")
                        else:
                            # Price left the zone → reset state so next entry fires
                            check_and_update_zone_state(r.ticker, r.zone_status)
                else:
                    st.info(
                        "📱 **Telegram alerts not configured.** Open the "
                        "**📱 Telegram Alerts** panel in the sidebar to paste "
                        "your bot token + chat id."
                    )
        elif is_fresh_scan:
            st.info("No tickers in buy or sell zone right now.")

# ── Run analysis ───────────────────────────────────────────────────
if run_clicked and ticker:
    # Pre-flight: make sure the chosen provider has a key available.
    _missing_key = (
        (provider == "api"  and not os.environ.get("ANTHROPIC_API_KEY"))
        or (provider == "groq" and not os.environ.get("GROQ_API_KEY"))
    )
    if _missing_key:
        _name = "Anthropic" if provider == "api" else "Groq"
        st.error(
            f"No {_name} API key set. Open the **🔑 API Keys** panel in the "
            f"sidebar and paste your key, or pick a different provider."
        )
        st.stop()

    # A fresh run supersedes whatever was pinned for THIS ticker; other
    # tickers' views are untouched.
    st.session_state.setdefault("view_by_ticker", {}).pop(ticker, None)

    with st.status(f"Analyzing **{ticker}**...", expanded=True) as status:
        st.write("🔄 Running 3 agents (technical · fundamental · sentiment)...")

        # Live progress callback — surfaces rate-limit waits, auth errors,
        # connection issues, and agent failures inside the status box as they
        # happen, instead of silently waiting.
        def _progress_cb(level: str, message: str) -> None:
            if level == "rate_limit":
                st.warning(f"⏳ **Out of tokens** — {message}")
            elif level == "auth":
                st.error(f"🔑 **Auth issue** — {message}")
            elif level == "connection":
                st.error(f"🌐 **Connection issue** — {message}")
            elif level == "error":
                st.error(f"❌ {message}")
            elif level == "warn":
                st.warning(f"⚠️ {message}")
            elif level == "ok":
                st.write(f"✅ {message}")
            else:
                st.write(message)

        _pre_stats = _cost_tracker.get_session_stats()
        try:
            report, html_path = run_analysis_cached(
                ticker, provider, ollama_model,
                progress_callback=_progress_cb,
                base_url=st.session_state.get("last_used_base_url"),
            )
            # Capture per-run cost delta (only for paid Anthropic calls)
            _post_stats = _cost_tracker.get_session_stats()
            _run_cost = round(_post_stats["cost"] - _pre_stats["cost"], 4)
            _run_tokens = {
                k: _post_stats[k] - _pre_stats[k]
                for k in ("input", "output", "cache_write", "cache_read", "total")
            }
            st.session_state["last_run_cost"] = _run_cost
            st.session_state["last_run_tokens"] = _run_tokens
            # Invalidate the 24h/total cache so it refreshes
            st.session_state.pop("cost_24h_cache", None)
            # Remember it for this ticker. It was previously rendered only
            # inside `if run_clicked:`, which is true for a single rerun, so
            # any later click — including selecting another ticker — dropped
            # the report you had just waited for.
            if html_path:
                st.session_state.setdefault("view_by_ticker", {})[ticker] = {
                    "ticker": ticker,
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "html_path": html_path,
                    "verdict": report.verdict,
                    "composite_score": report.composite_score,
                    "confidence_pct": report.confidence_pct,
                    "time_horizon": report.time_horizon,
                }
            status.update(label=f"✅ Analysis complete for **{ticker}**", state="complete")
        except ConnectionError as e:
            status.update(label="❌ Connection error", state="error")
            st.error(str(e))
            st.stop()
        except ValueError as e:
            msg = str(e)
            if "ollama pull" in msg.lower() or "not pulled" in msg.lower():
                status.update(label="❌ Ollama model not available", state="error")
                st.error(msg)
                st.code("ollama list", language="bash")
            elif "groq_api_key" in msg.lower() or "console.groq.com" in msg.lower():
                status.update(label="❌ Groq API key not configured", state="error")
                st.error(msg)
                st.info("Add your free Groq API key to `.env`:  `GROQ_API_KEY=your-key-here`")
            else:
                status.update(label="❌ Invalid ticker or data error", state="error")
                st.error(msg)
                st.info(f"Make sure '{ticker}' is a valid Yahoo Finance ticker.")
            st.stop()
        except Exception as e:
            status.update(label="❌ Unexpected error", state="error")
            st.error(f"Unexpected error: {e}")
            st.code(traceback.format_exc())
            st.stop()

    # ── Result summary banner ──────────────────────────────────────
    verdict_colors = {
        "STRONG BUY": "🟢",
        "BUY": "🟩",
        "HOLD": "🟡",
        "SELL": "🟠",
        "STRONG SELL": "🔴",
    }
    icon = verdict_colors.get(report.verdict, "⚪")
    st.success(
        f"{icon} **{report.verdict}** &nbsp;|&nbsp; "
        f"Score: **{report.composite_score:.1f}/10** &nbsp;|&nbsp; "
        f"Confidence: **{report.confidence_pct:.0f}%** &nbsp;|&nbsp; "
        f"Horizon: **{report.time_horizon}**"
    )

    # ── Embedded HTML report ───────────────────────────────────────
    _render_html_report(html_path)
