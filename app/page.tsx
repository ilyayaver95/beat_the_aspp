import Link from "next/link";
import { redirect } from "next/navigation";

import { auth, signOut } from "@/auth";
import { BottomNav } from "@/components/BottomNav";
import { currency, percent } from "@/lib/format";
import { PyApiError, pyFetch } from "@/lib/pyapi";
import type { Snapshot } from "@/lib/types";

/**
 * app/page.tsx
 * ============
 * The hub. Two destinations — the portfolio and the analysis tool —
 * with the portfolio's headline figure shown inline so the most-checked
 * number needs no navigation at all.
 *
 * Uses BottomNav directly rather than AppShell: this IS the back
 * destination, so a back arrow pointing at itself would be nonsense.
 */
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const session = await auth();
  if (!session?.user) redirect("/login");

  // The portfolio summary is a nicety, not the point of the page — a
  // Yahoo hiccup should not take the whole hub down with it.
  let snapshot: Snapshot | null = null;
  try {
    snapshot = await pyFetch<Snapshot>("/api/py/snapshot");
  } catch (err) {
    if (err instanceof PyApiError && err.status === 401) redirect("/login");
    snapshot = null;
  }

  async function doSignOut() {
    "use server";
    await signOut({ redirectTo: "/login" });
  }

  const gain = snapshot?.summary.total_gain ?? 0;

  return (
    <div className="min-h-dvh bg-ink-950">
      <header className="pt-safe px-safe">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 pt-6 pb-2">
          <div>
            <p className="text-[13px] text-ink-500">Signed in as</p>
            <p className="text-[17px] font-semibold text-ink-100">
              {session.user.name}
            </p>
          </div>
          <form action={doSignOut}>
            <button className="rounded-lg px-3 py-2 text-sm text-ink-400 transition-colors hover:bg-white/6 hover:text-ink-100">
              Log out
            </button>
          </form>
        </div>
      </header>

      <main className="px-safe mx-auto max-w-3xl px-5 pt-4 pb-28 lg:pb-10">
        <h1 className="mb-5 text-[28px] leading-tight font-semibold tracking-tight text-ink-100">
          Beat the ASPP
        </h1>

        <div className="grid gap-3 sm:grid-cols-2">
          {/* Portfolio — live, with the headline number inline. */}
          <Link
            href="/portfolio"
            className="group relative overflow-hidden rounded-3xl border border-white/8 bg-gradient-to-b from-ink-850 to-ink-900 p-5 transition-colors hover:border-white/16"
          >
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -top-20 -right-12 h-44 w-44 rounded-full bg-brand-500/12 blur-3xl"
            />
            <div className="relative">
              <div className="mb-3 flex items-center gap-2">
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="h-5 w-5 text-brand-400"
                  aria-hidden="true"
                >
                  <path d="M3 17.5 9 11l4 4 8-8.5M21 6.5h-4.5M21 6.5V11" />
                </svg>
                <span className="text-[15px] font-semibold text-ink-100">
                  Portfolio
                </span>
              </div>

              {snapshot ? (
                <>
                  <p className="text-[30px] leading-none font-semibold tracking-tight text-ink-100">
                    {currency(snapshot.summary.total_value)}
                  </p>
                  <p
                    className={`mt-2 text-[14px] ${gain >= 0 ? "text-gain" : "text-loss"}`}
                  >
                    {gain >= 0 ? "▲" : "▼"} {currency(gain)}{" "}
                    <span className="opacity-80">
                      {percent(snapshot.summary.total_return_pct)}
                    </span>
                  </p>
                  <p className="mt-3 text-[13px] text-ink-500">
                    {snapshot.summary.open_positions} open positions · holdings,
                    trades and history
                  </p>
                </>
              ) : (
                <p className="text-[14px] text-ink-400">
                  Holdings, trades, allocation and history.
                </p>
              )}
            </div>
          </Link>

          {/* Analysis — three agents plus synthesis, per ticker. */}
          <Link
            href="/analysis"
            className="group rounded-3xl border border-white/8 bg-ink-900 p-5 transition-colors hover:border-white/16"
          >
            <div className="mb-3 flex items-center gap-2">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-5 w-5 text-brand-400"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.6-3.6" />
              </svg>
              <span className="text-[15px] font-semibold text-ink-100">
                Analysis
              </span>
            </div>
            <p className="text-[14px] text-ink-400">
              Three-agent research on any ticker: technical, fundamental and
              sentiment, synthesised into a verdict.
            </p>
            <p className="mt-3 text-[13px] text-ink-500">
              Type a ticker and run it →
            </p>
          </Link>
        </div>

        <Link
          href="/account"
          className="mt-3 flex items-center justify-between rounded-2xl border border-white/8 bg-ink-900 px-5 py-4 transition-colors hover:border-white/16"
        >
          <span className="text-[15px] font-medium text-ink-100">Account</span>
          <span className="text-[13px] text-ink-500">
            Change password, sign out →
          </span>
        </Link>
      </main>

      <BottomNav />
    </div>
  );
}
