import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Token and spend totals, scoped to this user or the whole deployment. */
export async function GET(request: Request) {
  const scope = new URL(request.url).searchParams.get("scope") === "all" ? "all" : "me";
  try {
    return NextResponse.json(await pyFetch(`/api/py/costs?scope=${scope}`));
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
