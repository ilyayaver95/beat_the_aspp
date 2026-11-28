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
    <div className="relative flex min-h-dvh flex-col justify-center overflow-hidden bg-app px-5 py-10">

      <main className="pt-safe pb-safe relative mx-auto w-full max-w-sm">
        <div className="mb-7 flex flex-col items-center text-center">
          <Image
            src="/icon-192.png"
            alt=""
            width={56}
            height={56}
            className="mb-4 rounded-ctl shadow-lg shadow-black/40"
            priority
          />
          <h1 className="text-headline leading-tight font-semibold tracking-tight text-ink">
            {title}
          </h1>
          {subtitle && (
            <p className="mt-1.5 text-body text-faint">{subtitle}</p>
          )}
        </div>

        <div className="rounded-card border border-line bg-surface/80 p-5 backdrop-blur-xl">
          {children}
        </div>
      </main>
    </div>
  );
}
