import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** The watchlist grid: favourites with stored verdicts and live prices. */
export async function GET() {
  try {
    return NextResponse.json(await pyFetch("/api/py/favorites-grid"));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}

export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  const ticker = String(body.ticker ?? "").trim();
  if (!ticker) {
    return NextResponse.json({ error: "ticker is required" }, { status: 400 });
  }
  try {
    await pyFetch("/api/py/favorites", {
      method: "POST",
      body: JSON.stringify({ ticker }),
    });
    return NextResponse.json({ ok: true });
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}

export async function DELETE(request: Request) {
  const ticker = new URL(request.url).searchParams.get("ticker")?.trim();
  if (!ticker) {
    return NextResponse.json({ error: "ticker is required" }, { status: 400 });
  }
  try {
    await pyFetch(`/api/py/favorites?ticker=${encodeURIComponent(ticker)}`, {
      method: "DELETE",
    });
    return NextResponse.json({ ok: true });
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
