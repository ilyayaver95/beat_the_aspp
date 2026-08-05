import Image from "next/image";
import type { ReactNode } from "react";

/**
 * components/AuthLayout.tsx
 * =========================
 * Shared frame for login / register / forgot.
 *
 * Vertically centred on a phone but with real top padding under the
 * notch, and min-h-dvh rather than min-h-screen so the iOS URL bar
 * collapsing does not leave a gap at the bottom.
 */
export function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <div className="relative flex min-h-dvh flex-col justify-center overflow-hidden bg-ink-950 px-5 py-10">
      {/* Decorative bloom behind the card. */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-40 left-1/2 h-[420px] w-[420px] -translate-x-1/2 rounded-full bg-brand-500/10 blur-[100px]"
      />

      <main className="pt-safe pb-safe relative mx-auto w-full max-w-sm">
        <div className="mb-7 flex flex-col items-center text-center">
          <Image
            src="/icon-192.png"
            alt=""
            width={56}
            height={56}
            className="mb-4 rounded-[14px] shadow-lg shadow-black/40"
            priority
          />
          <h1 className="text-[26px] leading-tight font-semibold tracking-tight text-ink-100">
            {title}
          </h1>
          {subtitle && (
            <p className="mt-1.5 text-[15px] text-ink-500">{subtitle}</p>
          )}
        </div>

        <div className="rounded-3xl border border-white/8 bg-ink-900/80 p-5 backdrop-blur-xl">
          {children}
        </div>
      </main>
    </div>
  );
}
