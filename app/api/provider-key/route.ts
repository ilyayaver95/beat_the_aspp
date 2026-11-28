import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/**
 * Check a provider key and save it (or remove it, with key: "").
 * Answers with the refreshed provider list, so the picker can redraw
 * its status dots without a second request.
 */
export async function POST(request: Request) {
  const body = await request.json().catch(() => ({}));
  try {
    return NextResponse.json(
      await pyFetch("/api/py/provider-key", {
        method: "POST",
        body: JSON.stringify({
          provider: String(body.provider ?? ""),
          key: String(body.key ?? ""),
        }),
      }),
    );
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
