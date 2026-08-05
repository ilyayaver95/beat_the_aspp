"use server";

/**
 * app/register/actions.ts
 * =======================
 * Account signup. Ports the "Create account" tab of _render_login_page()
 * in auth.py.
 *
 * Validation lives in auth_db.register_user — username shape, password
 * length, email format, and both uniqueness checks — so its messages are
 * surfaced verbatim rather than restated here.
 */
import { PyApiError, pyFetchNoSession } from "@/lib/pyapi";

export type RegisterState = { error?: string; ok?: boolean; username?: string };

export async function registerUser(
  _prev: RegisterState,
  formData: FormData,
): Promise<RegisterState> {
  const username = String(formData.get("username") ?? "").trim();
  const email = String(formData.get("email") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  const confirm = String(formData.get("confirm_password") ?? "");

  if (password !== confirm) return { error: "Passwords do not match." };

  try {
    await pyFetchNoSession("/api/py/register", {
      method: "POST",
      body: JSON.stringify({ username, email, password }),
    });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }

  // Deliberately no auto sign-in. signIn() redirects by throwing, which
  // is awkward to distinguish from a real failure inside a try block,
  // and sending someone to a login form they just set credentials for is
  // a clearer confirmation that the account exists.
  return { ok: true, username };
}
