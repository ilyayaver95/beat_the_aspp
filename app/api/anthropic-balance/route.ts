import { NextResponse } from "next/server";

import { PyApiError, pyFetch } from "@/lib/pyapi";

/** Record the Claude console balance as of now; amount: null clears it. */
export async function PUT(request: Request) {
  const body = await request.json().catch(() => ({}));
  const amount =
    body.amount === null || body.amount === undefined || body.amount === ""
      ? null
      : Number(body.amount);
  if (amount !== null && !Number.isFinite(amount)) {
    return NextResponse.json({ error: "Enter a dollar amount." }, { status: 400 });
  }
  try {
    return NextResponse.json(
      await pyFetch("/api/py/anthropic-balance", {
        method: "PUT",
        body: JSON.stringify({ amount }),
      }),
    );
  } catch (err) {
    if (err instanceof PyApiError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
