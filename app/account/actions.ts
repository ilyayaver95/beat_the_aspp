"use server";

/**
 * app/account/actions.ts
 * ======================
 * Change the signed-in user's password.
 *
 * The user id is never sent from here — pyFetch derives it from the
 * verified session, so this action cannot be pointed at another account.
 */
import { PyApiError, pyFetch } from "@/lib/pyapi";

export type AccountState = { error?: string; ok?: string };

export async function changePassword(
  _prev: AccountState,
  formData: FormData,
): Promise<AccountState> {
  const current = String(formData.get("current_password") ?? "");
  const next = String(formData.get("new_password") ?? "");
  const confirm = String(formData.get("confirm_password") ?? "");

  if (next !== confirm) return { error: "New passwords do not match." };

  try {
    await pyFetch("/api/py/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: current, new_password: next }),
    });
  } catch (err) {
    if (err instanceof PyApiError) return { error: err.message };
    throw err;
  }

  return { ok: "Password updated." };
}
