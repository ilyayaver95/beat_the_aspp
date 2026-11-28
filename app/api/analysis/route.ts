import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/**
 * Server-side proxy for the analysis endpoints.
 *
 * The browser drives these (type a ticker, press Run) but must never
 * hold INTERNAL_API_SECRET, so the call is relayed here where pyFetch
 * can attach the secret and the session's user id.
 *
 * maxDuration is raised because a run is three agent LLM calls plus a
 * synthesis — around 15–60s depending on provider and ticker.
 */
export const maxDuration = 300;

export async function GET(request: Request) {
  const ticker = new URL(request.url).searchParams.get("ticker")?.trim();
  const path = ticker
    ? `/api/py/analysis?ticker=${encodeURIComponent(ticker)}`
    : "/api/py/analyses";

  try {
    return NextResponse.json(await pyFetch(path));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}

/**
 * Providers this route will forward.
 *
 * An allowlist, NOT a ternary. The previous
 * `provider === "groq" ? "groq" : "api"` silently rewrote every
 * unrecognised provider to Anthropic, so picking Gemini ran Claude and
 * failed with an Anthropic billing error. A new provider must be added
 * here as well as in services/api_app.py — an unknown one is now
 * rejected loudly instead of being redirected. Keep it in step with
 * ANALYSIS_PROVIDERS there and with the ids /api/py/models advertises,
 * or the UI draws a button this route refuses — which is exactly what
 * happened to "local".
 */
const PROVIDERS = new Set(["groq", "gemini", "api", "local"]);

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  const ticker = String(body.ticker ?? "").trim();
  if (!ticker) {
    return NextResponse.json({ error: "ticker is required" }, { status: 400 });
  }

  const provider = String(body.provider ?? "groq");
  if (!PROVIDERS.has(provider)) {
    return NextResponse.json(
      { error: `Unknown provider "${provider}".` },
      { status: 400 },
    );
  }

  try {
    const data = await pyFetch("/api/py/analyze", {
      method: "POST",
      body: JSON.stringify({
        ticker,
        provider,
        model: String(body.model ?? ""),
      }),
    });
    return NextResponse.json(data);
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
