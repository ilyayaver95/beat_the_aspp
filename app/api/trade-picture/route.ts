import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/**
 * Server-side proxy for the trade-picture chart.
 *
 * The chart is fetched from the browser when you pick a ticker, but the
 * browser must never hold INTERNAL_API_SECRET. This route runs on the
 * server, so pyFetch can attach the secret and the user id from the
 * verified session.
 */
export async function GET(request: Request) {
  const ticker = new URL(request.url).searchParams.get("ticker")?.trim();
  if (!ticker) {
    return NextResponse.json({ error: "ticker is required" }, { status: 400 });
  }

  try {
    const data = await pyFetch(
      `/api/py/trade-picture?ticker=${encodeURIComponent(ticker)}`,
    );
    return NextResponse.json(data);
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
