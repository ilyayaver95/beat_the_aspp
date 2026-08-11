import Link from "next/link";
import type { ReactNode } from "react";

import { BottomNav } from "@/components/BottomNav";
import { FeatureTour } from "@/components/FeatureTour";
import { ThemeToggle } from "@/components/ThemeToggle";

/**
 * components/AppShell.tsx
 * =======================
 * Chrome for the signed-in pages: sticky header, scrolling content, and
 * the mobile tab bar.
 *
 * Every page reachable from here must be escapable WITHOUT the tab bar,
 * because the bar is lg:hidden. A desktop /account with only an Account
 * link in the header was a dead end — hence the header links below, and
 * the back arrow on any page that is not the hub.
 */
const NAV = [
  { href: "/portfolio", label: "Portfolio" },
  { href: "/analysis", label: "Analysis" },
  { href: "/account", label: "Account" },
];

export function AppShell({
  title,
  subtitle,
  action,
  backHref = "/",
  showBack = true,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  action?: ReactNode;
  backHref?: string;
  showBack?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="min-h-dvh bg-app">
      <header className="pt-safe px-safe sticky top-0 z-30 border-b border-line bg-app/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            {showBack && (
              <Link
                href={backHref}
                aria-label="Back"
                className="-ml-2 shrink-0 rounded-full p-2 text-muted transition-colors hover:bg-wash hover:text-ink"
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="h-5 w-5"
                  aria-hidden="true"
                >
                  <path d="m15 18-6-6 6-6" />
                </svg>
              </Link>
            )}
            <div className="min-w-0">
              <h1 className="truncate text-title font-semibold tracking-tight text-ink">
                {title}
              </h1>
              {subtitle && (
                <p className="truncate text-caption text-faint">{subtitle}</p>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1">
            {action}
            <nav aria-label="Sections" className="hidden items-center gap-1 lg:flex">
              {NAV.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className="rounded-ctl px-3 py-1.5 text-body text-muted transition-colors hover:bg-wash hover:text-ink"
                >
                  {item.label}
                </Link>
              ))}
            </nav>
            <FeatureTour />
            <ThemeToggle />
          </div>
        </div>
      </header>

      {/* pb-28 clears the tab bar on mobile; lg drops it since the bar hides. */}
      <main className="px-safe mx-auto max-w-6xl px-4 pt-5 pb-28 sm:px-6 lg:pb-10">
        {children}
      </main>

      <BottomNav />
    </div>
  );
}
