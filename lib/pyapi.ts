/**
 * lib/pyapi.ts
 * ============
 * Server-side bridge to the Python portfolio API (api/index.py).
 *
 * The browser never calls Python directly. This runs on the server,
 * reads the verified Auth.js session, and forwards the user's id
 * alongside a shared secret. api/index.py rejects anything without a
 * matching secret, so `X-User-Id` cannot be forged by a client.
 *
 * Calling this from client code would leak INTERNAL_API_SECRET into the
 * bundle — use it only from route handlers, server components and
 * server actions.
 */
import "server-only";

import { auth } from "@/auth";

/**
 * Where the Python API lives.
 *
 * On Vercel the app calls itself over HTTP, so it needs an absolute
 * origin. Prefer the stable production domain: VERCEL_URL is the
 * per-deployment hostname, which Deployment Protection can gate — a
 * self-call would then get an auth page instead of JSON.
 *
 * PY_API_BASE_URL is a local-dev override pointing at uvicorn. It must
 * never be set in the Vercel environment (and .vercelignore keeps .env
 * out of the bundle, which is how it leaked into production once).
 */
const BASE =
  process.env.PY_API_BASE_URL ??
  (process.env.VERCEL_PROJECT_PRODUCTION_URL
    ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
    : process.env.VERCEL_URL
      ? `https://${process.env.VERCEL_URL}`
      : "http://127.0.0.1:8010");

export class PyApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "PyApiError";
  }
}

/** Shared transport. `userId` is omitted for the session-less routes. */
async function call<T>(
  path: string,
  init: RequestInit,
  userId?: string,
): Promise<T> {
  const secret = process.env.INTERNAL_API_SECRET;
  if (!secret) {
    throw new PyApiError(
      503,
      "INTERNAL_API_SECRET is not set — the Python API will reject every call.",
    );
  }

  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-Internal-Secret": secret,
      ...(userId ? { "X-User-Id": userId } : {}),
      ...(init.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    // The Python side turns portfolio_baseline_db's ValueErrors into
    // {"detail": "Quantity must be a positive number."}. Surface that
    // text so the UI shows the real rule rather than a generic failure.
    let detail = `Python API returned ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = body.detail[0].msg;
      }
    } catch {
      /* non-JSON error body — keep the status-code message */
    }
    throw new PyApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

/**
 * Call the Python API as the currently signed-in user.
 *
 * Throws PyApiError(401) when there is no session — callers should treat
 * that as "redirect to /login", never as an empty portfolio.
 */
export async function pyFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const session = await auth();
  const userId = session?.user?.id;
  if (!userId) {
    throw new PyApiError(401, "Not signed in.");
  }
  return call<T>(path, init, userId);
}

/**
 * Call a session-less Python endpoint — currently the password-reset
 * pair, whose callers have no account access by definition.
 *
 * Use this ONLY for routes declared with SecretOnly in
 * services/api_app.py. Anything reading or writing user data must go
 * through pyFetch, so the user id always comes from a verified session
 * instead of from whoever is asking.
 */
export async function pyFetchNoSession<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  return call<T>(path, init);
}
