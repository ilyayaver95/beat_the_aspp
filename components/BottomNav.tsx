"use client";

/**
 * components/BottomNav.tsx
 * ========================
 * iOS-style tab bar. Fixed to the bottom, inset above the home
 * indicator, and hidden on large screens where the header nav takes
 * over.
 *
 * Targets are 44px+ tall — Apple's floor for a comfortable tap.
 */
import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  {
    href: "/",
    label: "Home",
    icon: <path d="M3 10.5 12 3l9 7.5M5.5 9.5V20h13V9.5" />,
  },
  {
    href: "/portfolio",
    label: "Portfolio",
    icon: <path d="M3 17.5 9 11l4 4 8-8.5M21 6.5h-4.5M21 6.5V11" />,
  },
  {
    href: "/analysis",
    label: "Analysis",
    icon: (
      <>
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.6-3.6" />
      </>
    ),
  },
  {
    href: "/account",
    label: "Account",
    icon: (
      <>
        <circle cx="12" cy="8" r="3.5" />
        <path d="M4.5 20a7.5 7.5 0 0 1 15 0" />
      </>
    ),
  },
];

export function BottomNav() {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Primary"
      className="pb-safe fixed inset-x-0 bottom-0 z-40 border-t border-white/8 bg-ink-950/85 backdrop-blur-xl lg:hidden"
    >
      <ul className="mx-auto flex max-w-md items-stretch justify-around">
        {TABS.map((tab) => {
          const active = pathname === tab.href;
          return (
            <li key={tab.href} className="flex-1">
              <Link
                href={tab.href}
                aria-current={active ? "page" : undefined}
                className={`flex min-h-[52px] flex-col items-center justify-center gap-1 pt-2 pb-1 text-[11px] font-medium transition-colors ${
                  active ? "text-brand-400" : "text-ink-500 active:text-ink-300"
                }`}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="h-[22px] w-[22px]"
                  aria-hidden="true"
                >
                  {tab.icon}
                </svg>
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
