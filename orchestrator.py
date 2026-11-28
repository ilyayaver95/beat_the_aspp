"""
orchestrator.py
===============
The Orchestrator: coordinates all three agents and synthesizes their
reports into a final analyst verdict, then generates an HTML report.

HOW IT WORKS:
  1. Run all 3 agents IN PARALLEL using ThreadPoolExecutor
  2. Collect structured reports + raw data from each agent
  3. Call Claude Opus 4.6 with Adaptive Thinking for synthesis
  4. Generate an HTML report with candlestick chart, tables, quotes

CLAUDE API TECHNIQUES:
  - Adaptive Thinking: deep reasoning for the synthesis step
  - Effort "high": maximum quality for the final verdict
  - Streaming: real-time output to the user during synthesis
  - Parallel execution: 3 agents run simultaneously (~3x faster)
"""

import anthropic
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import os

from models.report import TechnicalReport, FundamentalReport, SentimentReport, FinalReport
from agents.technical_agent import run_technical_agent
from agents.fundamental_agent import run_fundamental_agent
from agents.sentiment_agent import run_sentiment_agent
from llm_client import create_llm_client, set_progress_callback
from cost_tracker import set_context


def _classify_error(exc: Exception) -> str:
    """Categorize an agent failure so the UI can show a clear icon/message."""
    msg = str(exc).lower()
    name = type(exc).__name__
    if "rate limit" in msg or "tokens/min" in msg or "ratelimit" in name.lower() or "429" in msg:
        return "rate_limit"
    if "401" in msg or "auth" in msg or "api key" in msg or "unauthorized" in msg:
        return "auth"
    if "connection" in msg or "timeout" in msg or "ssl" in msg or "network" in msg:
        return "connection"
    return "error"


# Providers whose free tier is metered per minute, where running the 3
# agents concurrently reliably trips the limit. Anthropic (paid) and a
# local server have no such ceiling and stay parallel.
RATE_LIMITED_PROVIDERS = frozenset({"groq", "gemini"})


def run_analysis(
    ticker: str,
    period: str = "1y",
    stream_output: bool = True,
    llm_provider: str = "api",
    llm_model: str = None,
    parallel_agents: bool | None = None,
    progress_callback=None,
    open_browser: bool = True,
    api_key: str | None = None,
    base_url: str | None = None,
) -> FinalReport:
    """
    Main orchestration function. Runs all 3 agents in parallel,
    synthesizes results, and generates an HTML report.

    Args:
        ticker:          Stock ticker to analyze (e.g., "DRS")
        period:          Historical price period for technical analysis
        stream_output:   If True, streams the synthesis to stdout in real-time
        llm_provider:    "api" (Anthropic Claude), "groq", or "ollama"
        llm_model:       Override model name for Ollama / Groq
        parallel_agents: Run the 3 agents concurrently. Default: False for
                         providers whose free tier is metered per minute
                         (see RATE_LIMITED_PROVIDERS), True otherwise —
                         3 parallel agents blow past those limits and all
                         three return fallback data.

    Returns:
        FinalReport — the complete analyst verdict
    """
    client = create_llm_client(
        llm_provider, llm_model, api_key=api_key, base_url=base_url
    )

    # Register progress callback for this thread so llm_client retries surface live.
    if progress_callback is not None:
        set_progress_callback(progress_callback)

    def _emit(level: str, message: str) -> None:
        if progress_callback is not None:
            try:
                progress_callback(level, message)
            except Exception:
                pass

    # Free tiers metered per minute cannot take 3 concurrent agents: the
    # three calls land in the same quota window and all three fail with the
    # same rate-limit error. This rule used to name Groq alone; Gemini was
    # added later with the same kind of limit and inherited the wrong
    # default, which is why a Gemini scan lost all three agents at once.
    if parallel_agents is None:
        parallel_agents = llm_provider not in RATE_LIMITED_PROVIDERS
    max_workers = 3 if parallel_agents else 1

    print(f"\n{'='*60}")
    print(f"  ANALYZING: {ticker.upper()}")
    print(f"{'='*60}")
    mode = ("in parallel" if parallel_agents
            else "sequentially (free-tier rate-limit safe)")
    print(f"  Running 3 agents {mode}...\n")
    _emit("info", f"Running 3 agents {mode}")

    # ── STEP 1: Run the 3 agents (parallel or sequential per provider) ─
    tech_report = fund_report = sent_report = None
    market_data = news_articles = None

    # Worker threads need the same progress callback so llm_client retries
    # inside agent calls can also emit live events to the UI — and the
    # same cost-tracker user. set_user() is thread-local, so without this
    # every agent call was logged with user_id NULL and "my costs" showed
    # only the synthesis call: 19 of the first 20 real rows were
    # unattributed.
    import cost_tracker as _ct
    _run_uid = _ct._get_user()

    def _worker_init():
        if progress_callback is not None:
            set_progress_callback(progress_callback)
        _ct.set_user(_run_uid)

    with ThreadPoolExecutor(max_workers=max_workers, initializer=_worker_init) as executor:
        futures = {
            executor.submit(run_technical_agent, ticker, period, client): "technical",
            executor.submit(run_fundamental_agent, ticker, client): "fundamental",
            executor.submit(run_sentiment_agent, ticker, None, client): "sentiment",
        }

        for future in as_completed(futures):
            agent_name = futures[future]
            try:
                result = future.result()
                if agent_name == "technical":
                    tech_report, market_data = result   # (TechnicalReport, raw_data)
                elif agent_name == "fundamental":
                    fund_report = result                 # FundamentalReport
                elif agent_name == "sentiment":
                    sent_report, news_articles = result  # (SentimentReport, articles)
                print(f"  [OK] {agent_name.capitalize()} agent complete")
                _emit("ok", f"{agent_name.capitalize()} agent complete")
            except Exception as e:
                print(f"  [FAIL] {agent_name.capitalize()} agent failed: {e}")
                import traceback; traceback.print_exc()
                _emit(_classify_error(e),
                      f"{agent_name.capitalize()} agent failed: {e}")

    # Fallbacks for failed agents — track which ones so the UI can warn.
    failed_agents = []
    if not tech_report:
        tech_report = _fallback_technical(ticker)
        failed_agents.append("technical")
    if not fund_report:
        fund_report = _fallback_fundamental(ticker)
        failed_agents.append("fundamental")
    if not sent_report:
        sent_report = _fallback_sentiment(ticker)
        failed_agents.append("sentiment")
    if news_articles is None:
        news_articles = []

    if failed_agents:
        warn_msg = (f"{len(failed_agents)} agent(s) returned fallback data "
                    f"(score=5.0): {', '.join(failed_agents)}. "
                    f"Verdict will be unreliable.")
        print(f"\n  [WARN] {warn_msg}")
        _emit("warn", warn_msg)

    # When EVERY agent fell back there is no analysis left to synthesise —
    # only three 5.0 placeholders. Continuing would spend one more API call
    # to dress them up as a verdict and then write that verdict over the
    # stored row. `analyses` is keyed by ticker alone and shared by every
    # user, so a rate-limited scan would replace real analyses with
    # fabricated neutral ones for everybody. Fail the ticker instead.
    if len(failed_agents) == 3:
        raise RuntimeError(
            f"All three agents failed for {ticker}, so there is nothing to "
            f"analyse — the previous stored analysis is left untouched. "
            f"Check the agent errors above (commonly a provider rate limit)."
        )

    # ── STEP 2: Synthesize into final report ──────────────────────────
    print(f"\n{'-'*60}")
    print(f"  SYNTHESIZING ANALYST REPORT...")
    print(f"{'-'*60}\n")

    final_report = _synthesize(
        ticker=ticker,
        tech=tech_report,
        fund=fund_report,
        sent=sent_report,
        client=client,
        stream=stream_output,
    )

    # ── STEP 3: Render the report, then save it with the analysis ────
    #
    # Built before saving so the stored row carries the same markup a
    # local run writes to reports/. Failure here must not lose the
    # analysis itself, so it degrades to storing no HTML.
    report_html = None
    try:
        from report_generator import build_html_report

        report_html = build_html_report(
            ticker=ticker,
            tech_report=tech_report,
            fund_report=fund_report,
            sent_report=sent_report,
            final_report=final_report,
            market_data=market_data,
            news_articles=news_articles,
            model_name=client.get_model_name(),
        )
    except Exception as e:
        print(f"\n  HTML report not rendered ({type(e).__name__}: {e})")

    from analysis_store import save_analysis
    json_path = save_analysis(
        ticker, tech_report, fund_report, sent_report, final_report,
        report_html=report_html,
    )
    print(f"\n  Analysis JSON saved: {json_path}")

    # ── STEP 4: Generate HTML report (optional) ───────────────────────
    #
    # The real output is the structured reports saved above; the HTML is
    # a local convenience. It is skipped entirely in a Vercel function,
    # where report_generator's plotly import is not installed (63 MB the
    # API bundle does not need) and the filesystem is read-only anyway.
    # Neither is a reason to fail an analysis that already succeeded.
    if report_html:
        try:
            import os as _os
            import webbrowser as _wb

            _os.makedirs("reports", exist_ok=True)
            _path = f"reports/{ticker}_{__import__('datetime').datetime.now():%Y-%m-%d}.html"
            with open(_path, "w", encoding="utf-8") as f:
                f.write(report_html)
            _abs = _os.path.abspath(_path)
            if open_browser:
                _wb.open(f"file://{_abs}")
            print(f"\n  HTML report saved: {_abs}")
        except OSError:
            # Read-only filesystem (a Vercel function). The report is
            # already stored in the database, which is what the web app
            # serves, so there is nothing to recover from here.
            print("\n  HTML report kept in the database (read-only filesystem).")

    return final_report


def _synthesize(
    ticker: str,
    tech: TechnicalReport,
    fund: FundamentalReport,
    sent: SentimentReport,
    client,
    stream: bool = True,
) -> FinalReport:
    """
    Synthesize all three agent reports into a final analyst verdict.
    Works with both Anthropic and Ollama clients.

    Anthropic: uses adaptive thinking + effort:high for maximum quality.
    Ollama:    uses plain completion (no extended thinking support).
    """
    from llm_client import AnthropicLLMClient, GroqLLMClient
    is_anthropic = isinstance(client, AnthropicLLMClient)
    # Groq and Ollama use the same path — Anthropic-specific params skipped

    set_context(ticker, "synthesis")
    system_prompt = _build_synthesis_system_prompt()
    user_prompt = _build_synthesis_user_prompt(ticker, tech, fund, sent)

    composite = round(tech.score * 0.35 + fund.score * 0.45 + sent.score * 0.20, 1)

    if stream:
        print(f"  Composite Score (pre-synthesis): {composite}/10")
        print(f"  Tech: {tech.score} x 35% | Fund: {fund.score} x 45% | Sent: {sent.score} x 20%")
        print(f"\n{'='*60}")
        print(f"  ANALYST REPORT - {ticker.upper()}")
        print(f"{'='*60}\n")

        # Build kwargs — Anthropic-specific params only sent to Anthropic
        stream_kwargs = dict(
            model="claude-opus-5-5",
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        if is_anthropic:
            stream_kwargs["thinking"] = {"type": "adaptive"}
            stream_kwargs["output_config"] = {"effort": "high"}

        full_text = ""
        with client.messages.stream(**stream_kwargs) as stream_obj:
            for event in stream_obj:
                if (
                    hasattr(event, "type")
                    and event.type == "content_block_delta"
                    and hasattr(event, "delta")
                    and hasattr(event.delta, "type")
                    and event.delta.type == "text_delta"
                ):
                    chunk = event.delta.text
                    print(chunk, end="", flush=True)
                    full_text += chunk
        print("\n")

        final_report = _parse_streamed_report(full_text, ticker, tech, fund, sent, composite, client)

    else:
        parse_kwargs = dict(
            model="claude-opus-5-5",
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            output_format=FinalReport,
        )
        if is_anthropic:
            parse_kwargs["thinking"] = {"type": "adaptive"}
            parse_kwargs["output_config"] = {"effort": "high"}

        response = client.messages.parse(**parse_kwargs)
        final_report = response.parsed_output

    final_report.ticker = ticker
    final_report.technical_score = tech.score
    final_report.fundamental_score = fund.score
    final_report.sentiment_score = sent.score
    final_report.composite_score = composite
    final_report.current_price = tech.current_price
    final_report.report_date = datetime.now().strftime("%Y-%m-%d")
    return final_report


def _build_synthesis_system_prompt() -> str:
    return """You are a Senior Equity Research Analyst and Portfolio Strategist at a top-tier
investment bank with 20+ years of experience. You synthesize technical, fundamental,
and sentiment signals into clear, actionable investment recommendations.

WEIGHTING FRAMEWORK:
  Fundamental Analysis: 45% (most important for medium/long-term)
  Technical Analysis:   35% (timing and entry points)
  Sentiment Analysis:   20% (confirming or contradicting signal)

VERDICT SCALE:
  8.5-10.0 → STRONG BUY   | 7.0-8.4 → BUY  | 5.0-6.9 → HOLD
  3.0-4.9  → SELL          | 0.0-2.9 → STRONG SELL

WHEN SIGNALS CONFLICT:
  - Strong fundamentals + weak technicals → BUY with timing caution
  - Weak fundamentals + strong technicals → HOLD/SELL, don't chase
  - Strong everything + poor sentiment → BUY (news lags reality)
  - Good sentiment + poor fundamentals → Cautious

STYLE: Write like a real analyst report. Confident, specific, data-driven.
Cite actual numbers. Reference real price levels. Be decisive.
The analyst_thesis must be 3-4 full sentences: the story, opportunity, and risk.

Return a JSON object matching the FinalReport schema exactly."""


def _build_synthesis_user_prompt(ticker, tech, fund, sent) -> str:
    composite = round(tech.score * 0.35 + fund.score * 0.45 + sent.score * 0.20, 1)

    def fmt(r):
        return json.dumps(r.model_dump(), indent=2, default=str)

    return f"""Synthesize these three reports for {fund.company_name} ({ticker}).

COMPOSITE: {composite}/10  (Tech {tech.score}x0.35 + Fund {fund.score}x0.45 + Sent {sent.score}x0.20)

=== TECHNICAL REPORT ===
{fmt(tech)}

=== FUNDAMENTAL REPORT ===
{fmt(fund)}

=== SENTIMENT REPORT ===
{fmt(sent)}

Produce the complete FinalReport JSON with your definitive verdict.
Think through where signals agree, where they conflict, and what matters most."""


def _parse_streamed_report(text, ticker, tech, fund, sent, composite, client) -> FinalReport:
    """
    Convert the streamed analyst narrative into a structured FinalReport.

    Uses claude-sonnet-5-5 (not Opus) — this is pure JSON extraction from
    an already-written narrative. Sonnet handles it perfectly at ~5x lower cost.
    """
    set_context(ticker, "synthesis_parse")
    response = client.messages.parse(
        model="claude-sonnet-5-5",
        max_tokens=4096,
        system="""Extract a structured FinalReport JSON from the analyst narrative below.
Derive all fields from the text. Return ONLY valid JSON matching the FinalReport schema.""",
        messages=[{"role": "user", "content": f"""Analyst narrative for {ticker}:

{text}

Context: ticker={ticker}, company={fund.company_name},
tech_score={tech.score}, fund_score={fund.score}, sent_score={sent.score},
composite={composite}, price={tech.current_price},
date={datetime.now().strftime('%Y-%m-%d')}"""}],
        output_format=FinalReport,
    )
    return response.parsed_output


# ── Fallbacks ─────────────────────────────────────────────────────────

def _fallback_technical(ticker):
    from models.report import MovingAverages
    return TechnicalReport(
        ticker=ticker, current_price=0.0, trend="Unknown", trend_strength="Unknown",
        moving_averages=MovingAverages(), score=5.0,
        summary="Technical data unavailable.", short_term_outlook="Unknown.",
    )

def _fallback_fundamental(ticker):
    from models.report import FundamentalMetric
    n = FundamentalMetric(grade="C", comment="Data unavailable")
    return FundamentalReport(
        ticker=ticker, company_name=ticker,
        revenue_growth_yoy=n, net_income_margin=n, pe_ratio=n,
        eps_growth=n, return_on_equity=n, debt_to_equity=n, free_cash_flow=n,
        score=5.0, summary="Fundamental data unavailable.",
    )

def _fallback_sentiment(ticker):
    return SentimentReport(
        ticker=ticker, company_name=ticker, articles_analyzed=0,
        date_range="Unknown", overall_sentiment="Neutral", sentiment_score=0.0,
        score=5.0, summary="Sentiment data unavailable.",
    )
