import Link from "next/link";
import { redirect } from "next/navigation";

import { auth, signIn } from "@/auth";
import { AuthLayout } from "@/components/AuthLayout";
import { PasswordField } from "@/components/PasswordField";

/**
 * Sign-in page. Replaces the "Log in" tab of _render_login_page()
 * in auth.py.
 *
 * Uses a server action rather than a client fetch, so the password is
 * posted straight to the server and never lands in client state.
 *
 * Register and Forgot-password are intentionally absent for now: both
 * live in Python (auth_db.register_user, create_password_reset_code)
 * and get exposed as endpoints in a later pass. The existing account
 * works today.
 */
export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; error?: string }>;
}) {
  const session = await auth();
  const { next, error } = await searchParams;

  if (session?.user) redirect(next || "/");

  async function authenticate(formData: FormData) {
    "use server";
    const target = (formData.get("next") as string) || "/";
    try {
      await signIn("credentials", {
        username: formData.get("username"),
        password: formData.get("password"),
        redirectTo: target,
      });
    } catch (err) {
      // next/navigation signals a successful redirect by throwing, so
      // that specific error must be rethrown or login silently fails.
      if (err instanceof Error && err.message === "NEXT_REDIRECT") throw err;
      if ((err as { digest?: string })?.digest?.startsWith("NEXT_REDIRECT")) {
        throw err;
      }
      redirect(
        `/login?error=1${next ? `&next=${encodeURIComponent(next)}` : ""}`,
      );
    }
  }

  return (
    <AuthLayout title="Welcome back" subtitle="Sign in to see your portfolio.">
      {error && (
        <p
          role="alert"
          className="mb-4 rounded-ctl border border-loss/40 bg-loss/10 px-3 py-2.5 text-body text-loss"
        >
          Invalid username or password.
        </p>
      )}

      <form action={authenticate} className="space-y-4">
        <input type="hidden" name="next" value={next ?? ""} />

        <div>
          <label
            htmlFor="username"
            className="mb-1.5 block text-caption font-medium text-muted"
          >
            Username
          </label>
          <input
            id="username"
            name="username"
            type="text"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            required
            className="min-h-[48px] w-full rounded-ctl border border-line bg-app px-3.5 text-ink outline-none transition-colors focus:border-signal"
          />
        </div>

        <PasswordField name="password" label="Password" />

        <button
          type="submit"
          className="min-h-[48px] w-full rounded-ctl bg-signal-fill font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99]"
        >
          Log in
        </button>
      </form>

      <div className="mt-5 space-y-2 border-t border-line pt-4 text-center text-body">
        <p>
          <Link href="/forgot" className="text-muted transition-colors hover:text-ink">
            Forgot your password?
          </Link>
        </p>
        <p>
          <Link href="/register" className="text-signal transition-colors hover:text-signal-press">
            Need an account? Create one
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}
