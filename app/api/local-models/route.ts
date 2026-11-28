import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/**
 * Models a self-hosted OpenAI-compatible server currently offers.
 *
 * Probing happens server-side (the browser cannot hold
 * INTERNAL_API_SECRET, and the Python side does the fetching anyway).
 * `base_url` is optional: the Account page passes what the user has
 * typed so they can test an endpoint before saving it, and the saved
 * one is used when it is absent.
 */
export async function GET(request: Request) {
  const baseUrl = new URL(request.url).searchParams.get("base_url")?.trim() ?? "";
  const path = baseUrl
    ? `/api/py/local-models?base_url=${encodeURIComponent(baseUrl)}`
    : "/api/py/local-models";

  try {
    return NextResponse.json(await pyFetch(path));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
