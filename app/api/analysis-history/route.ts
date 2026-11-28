import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Every stored run for a ticker, newest first. */
export async function GET(request: Request) {
  const ticker = new URL(request.url).searchParams.get("ticker")?.trim();
  if (!ticker) {
    return NextResponse.json({ error: "ticker is required" }, { status: 400 });
  }
  try {
    return NextResponse.json(
      await pyFetch(`/api/py/analysis-history?ticker=${encodeURIComponent(ticker)}`),
    );
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
