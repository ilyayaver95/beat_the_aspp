import Link from "next/link";
import { redirect } from "next/navigation";

import { auth, signOut } from "@/auth";
import { BottomNav } from "@/components/BottomNav";
import { FeatureTour } from "@/components/FeatureTour";
import { ThemeToggle } from "@/components/ThemeToggle";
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
    <div className="min-h-dvh bg-app">
      <header className="pt-safe px-safe">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-5 pt-6 pb-2">
          <div>
            <p className="text-caption text-faint">Signed in as</p>
            <p className="text-heading font-semibold text-ink">
              {session.user.name}
            </p>
          </div>
          <div className="flex items-center gap-1">
            <FeatureTour />
            <span data-tour="theme">
              <ThemeToggle />
            </span>
            <form action={doSignOut}>
              <button className="rounded-ctl px-3 py-2 text-body text-muted transition-colors hover:bg-wash hover:text-ink">
                Log out
              </button>
            </form>
          </div>
        </div>
      </header>

      <main className="px-safe mx-auto max-w-4xl px-5 pt-4 pb-28 lg:pb-10">
        <h1 className="mb-5 flex items-baseline gap-2 text-headline leading-tight font-semibold tracking-tight text-ink">
          Beat the ASPP
          <span aria-hidden="true" className="tnum text-caption text-signal">
            ▮
          </span>
        </h1>

        <div className="grid gap-3 sm:grid-cols-2">
          {/* Portfolio — live, with the headline number inline. */}
          <Link
            href="/portfolio"
            data-tour="portfolio-card"
            className="group rounded-card border border-line bg-surface p-5 transition-colors hover:border-line-strong"
          >
            <div className="relative">
              <div className="mb-3 flex items-center gap-2">
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="h-5 w-5 text-signal"
                  aria-hidden="true"
                >
                  <path d="M3 17.5 9 11l4 4 8-8.5M21 6.5h-4.5M21 6.5V11" />
                </svg>
                <span className="text-body font-semibold text-ink">
                  Portfolio
                </span>
              </div>

              {snapshot ? (
                <>
                  <p className="tnum text-display leading-none font-semibold tracking-tight text-ink">
                    {currency(snapshot.summary.total_value)}
                  </p>
                  <p
                    className={`mt-2 text-body ${gain >= 0 ? "text-gain" : "text-loss"}`}
                  >
                    {gain >= 0 ? "▲" : "▼"} {currency(gain)}{" "}
                    <span className="opacity-80">
                      {percent(snapshot.summary.total_return_pct)}
                    </span>
                  </p>
                  <p className="mt-3 text-caption text-faint">
                    {snapshot.summary.open_positions} open positions · holdings,
                    trades and history
                  </p>
                </>
              ) : (
                <p className="text-body text-muted">
                  Holdings, trades, allocation and history.
                </p>
              )}
            </div>
          </Link>

          {/* Analysis — three agents plus synthesis, per ticker. */}
          <Link
            href="/analysis"
            data-tour="analysis-card"
            className="group rounded-card border border-line bg-surface p-5 transition-colors hover:border-line-strong"
          >
            <div className="mb-3 flex items-center gap-2">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-5 w-5 text-signal"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="7" />
                <path d="m20 20-3.6-3.6" />
              </svg>
              <span className="text-body font-semibold text-ink">
                Analysis
              </span>
            </div>
            <p className="text-body text-muted">
              Three-agent research on any ticker: technical, fundamental and
              sentiment, synthesised into a verdict.
            </p>
            <p className="mt-3 text-caption text-faint">
              Type a ticker and run it →
            </p>
          </Link>
        </div>

        <Link
          href="/account"
          data-tour="account-link"
          className="mt-3 flex items-center justify-between rounded-card border border-line bg-surface px-5 py-4 transition-colors hover:border-line-strong"
        >
          <span className="text-body font-medium text-ink">Account</span>
          <span className="text-caption text-faint">
            Change password, sign out →
          </span>
        </Link>
      </main>

      <BottomNav />
    </div>
  );
}
