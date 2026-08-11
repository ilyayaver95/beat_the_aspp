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
        <section className="overflow-hidden rounded-card border border-line bg-surface">
          <dl className="divide-y divide-line text-body">
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="text-faint">Username</dt>
              <dd className="truncate font-medium text-ink">{me.username}</dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="shrink-0 text-faint">Email</dt>
              <dd className="truncate font-medium text-ink">
                {me.email || (
                  <span className="text-signal">
                    none — reset unavailable
                  </span>
                )}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3.5">
              <dt className="text-faint">Sign-in</dt>
              <dd className="font-medium text-ink">
                {me.is_google ? "Google" : "Password"}
              </dd>
            </div>
          </dl>
        </section>

        <section data-tour="password" className="rounded-card border border-line bg-surface p-4">
          <h2 className="mb-4 text-caption font-semibold uppercase tracking-wide text-muted">
            Change password
          </h2>
          {me.has_password ? (
            <ChangePasswordForm />
          ) : (
            <p className="text-body text-faint">
              This account signs in with Google, so there is no password to
              change.
            </p>
          )}
        </section>

        <SettingsForms initial={settings} />

        <form action={doSignOut}>
          <button className="min-h-[48px] w-full rounded-card border border-line bg-surface font-medium text-loss transition-colors hover:bg-wash">
            Log out
          </button>
        </form>
      </div>
    </AppShell>
  );
}
