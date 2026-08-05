/**
 * lib/db.ts
 * =========
 * Postgres pool for the Next.js side.
 *
 * Reads the SAME `DATABASE_URL` that db.py reads, so the web app, the
 * Python functions and the local Streamlit app all resolve to one Neon
 * database. That shared env var is the whole sync mechanism.
 *
 * Only auth touches Postgres from TypeScript. Portfolio data goes
 * through the Python API, so the validation and P&L rules in
 * portfolio_baseline_db.py stay the single source of truth instead of
 * being reimplemented here.
 */
import { Pool } from "pg";

declare global {
  var _pgPool: Pool | undefined;
}

function createPool(): Pool {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error(
      "DATABASE_URL is not set. Point it at the Neon connection string — " +
        "the same value db.py uses.",
    );
  }

  return new Pool({
    connectionString,
    // node-postgres does not act on `sslmode=require` in the URL the way
    // psycopg does, so TLS is enabled explicitly. Neon terminates TLS at
    // its proxy with a cert node cannot chain to by default.
    ssl: connectionString.includes("localhost")
      ? undefined
      : { rejectUnauthorized: false },
    max: 3, // serverless: many short-lived instances, few connections each
    idleTimeoutMillis: 10_000,
    connectionTimeoutMillis: 10_000,
  });
}

/**
 * One pool per process, created on first use.
 *
 * Lazy on purpose: `next build` imports every module to collect page
 * data, so building at module scope would demand DATABASE_URL at build
 * time and fail any CI or preview build that only has runtime env vars.
 *
 * Cached on globalThis so Next's dev-mode hot reload does not open a new
 * pool on every edit and exhaust Neon's connection limit.
 */
export function getPool(): Pool {
  if (!global._pgPool) global._pgPool = createPool();
  return global._pgPool;
}

/** Convenience wrapper — `pool.query(...)` without touching the pool at import time. */
export const pool = {
  query: <T extends import("pg").QueryResultRow = never>(
    text: string,
    values?: unknown[],
  ) => getPool().query<T>(text, values),
};
