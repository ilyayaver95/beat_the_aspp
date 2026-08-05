import { PyApiError } from "@/lib/pyapi";

/**
 * Serves the stored HTML report for a ticker.
 *
 * Returned as text/html so an <iframe> can render it directly — this is
 * the same document report_generator writes to reports/ locally, so the
 * two are identical by construction.
 *
 * pyFetch parses JSON, so the raw text is fetched here instead. The
 * secret and user id still come from the verified session.
 */
export const maxDuration = 60;

export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const ticker = params.get("ticker")?.trim();
  const entryId = params.get("entry_id")?.trim();
  if (!ticker && !entryId) {
    return new Response("ticker or entry_id is required", { status: 400 });
  }

  try {
    // entry_id targets one run from the history; ticker gets the latest.
    const path = entryId
      ? `/api/py/history-report?entry_id=${encodeURIComponent(entryId)}`
      : `/api/py/report?ticker=${encodeURIComponent(ticker!)}`;
    const html = await pyFetchText(path);
    return new Response(html, {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        // No CSP here on purpose. The <iframe> renders this with
        // sandbox="allow-scripts", which puts the document in an opaque
        // origin — a policy written in terms of 'self' then matches
        // nothing and the page renders blank. The sandbox attribute is
        // already what blocks forms, popups and top-level navigation;
        // this is our own generated markup, not user input.
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (err) {
    if (err instanceof PyApiError) {
      return new Response(err.message, { status: err.status });
    }
    throw err;
  }
}

/** Same headers as pyFetch, but returns the body as text. */
async function pyFetchText(path: string): Promise<string> {
  const { auth } = await import("@/auth");
  const session = await auth();
  const userId = session?.user?.id;
  if (!userId) throw new PyApiError(401, "Not signed in.");

  const secret = process.env.INTERNAL_API_SECRET;
  if (!secret) throw new PyApiError(503, "INTERNAL_API_SECRET is not set.");

  const base =
    process.env.PY_API_BASE_URL ??
    (process.env.VERCEL_PROJECT_PRODUCTION_URL
      ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
      : process.env.VERCEL_URL
        ? `https://${process.env.VERCEL_URL}`
        : "http://127.0.0.1:8010");

  const res = await fetch(`${base}${path}`, {
    headers: { "X-Internal-Secret": secret, "X-User-Id": userId },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Report unavailable (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new PyApiError(res.status, detail);
  }
  return res.text();
}
