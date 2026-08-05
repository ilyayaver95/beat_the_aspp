import { redirect } from "next/navigation";

import { signOut } from "@/auth";
import { AppShell } from "@/components/AppShell";
import { PyApiError, pyFetch } from "@/lib/pyapi";

import { ChangePasswordForm } from "./ChangePasswordForm";
import { SettingsForms, type Settings } from "./SettingsForms";

export const dynamic = "force-dynamic";

type Me = {
  id: number;
  username: string;
  email: string;
  has_password: boolean;
  is_google: boolean;
};

export default async function AccountPage() {
  let me: Me;
  let settings: Settings | null = null;
  try {
    // Settings are secondary — the page must still render without them.
    [me, settings] = await Promise.all([
      pyFetch<Me>("/api/py/me"),
      pyFetch<Settings>("/api/py/settings").catch(() => null),
    ]);
  } catch (err) {
    if (err instanceof PyApiError && err.status === 401) redirect("/login");
    throw err;
  }

  async function doSignOut() {
    "use server";
    await signOut({ redirectTo: "/login" });
  }

  return (
    <AppShell title="Account" subtitle={me.username} backHref="/">
      <div className="mx-auto max-w-lg space-y-4">
        <section className="overflow-hidden rounded-2xl border border-white/8 bg-ink-900">
          <dl className="divide-y divide-white/6 text-sm">
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="text-ink-500">Username</dt>
              <dd className="truncate font-medium text-ink-100">{me.username}</dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="shrink-0 text-ink-500">Email</dt>
              <dd className="truncate font-medium text-ink-100">
                {me.email || (
                  <span className="text-amber-400">
                    none — reset unavailable
                  </span>
                )}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="text-ink-500">Sign-in</dt>
              <dd className="font-medium text-ink-100">
                {me.is_google ? "Google" : "Password"}
              </dd>
            </div>
          </dl>
        </section>

        <section className="rounded-2xl border border-white/8 bg-ink-900 p-4">
          <h2 className="mb-4 text-[13px] font-semibold uppercase tracking-wide text-ink-400">
            Change password
          </h2>
          {me.has_password ? (
            <ChangePasswordForm />
          ) : (
            <p className="text-sm text-ink-500">
              This account signs in with Google, so there is no password to
              change.
            </p>
          )}
        </section>

        <SettingsForms initial={settings} />

        <form action={doSignOut}>
          <button className="min-h-[48px] w-full rounded-2xl border border-white/8 bg-ink-900 font-medium text-loss transition-colors hover:bg-white/4">
            Log out
          </button>
        </form>
      </div>
    </AppShell>
  );
}
