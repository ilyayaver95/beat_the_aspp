import type { NextConfig } from "next";

/**
 * In production the Python API needs no rewrite at all: the function
 * file is named api/py/[...path].py, so Vercel's filesystem router
 * already owns /api/py/* and passes the original path through.
 *
 * In development it is a separate uvicorn process, so requests are
 * proxied to it — that keeps local dev working without extra config.
 */
const nextConfig: NextConfig = {
  async rewrites() {
    if (process.env.NODE_ENV !== "development") return [];

    const base = process.env.PY_API_BASE_URL ?? "http://127.0.0.1:8010";
    return [{ source: "/api/py/:path*", destination: `${base}/api/py/:path*` }];
  },
};

export default nextConfig;
