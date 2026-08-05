import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Remaining analysis runs for the signed-in user. */
export async function GET() {
  try {
    return NextResponse.json(await pyFetch("/api/py/analysis-quota"));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
