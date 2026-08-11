"use server";

/**
 * app/forgot/actions.ts
 * =====================
 * Password-reset server actions. Ports _render_reset_tab() in auth.py.
 *
 * Both call the Python API, so auth_db keeps ownership of code
 * generation, the 15-minute expiry, single use, and the 60-second
 * cooldown — none of that is re-implemented here.
 */
import { PyApiError, pyFetchNoSession } from "@/lib/pyapi";

export type ResetState = {
  stage: "request" | "verify" | "done";
  email?: string;
  error?: string;
  notice?: string;
};

export async function requestCode(
  _prev: ResetState,
  formData: FormData,
): Promise<ResetState> {
  const email = String(formData.get("email") ?? "").trim();
  if (!email) {
    return { stage: "request", error: "Enter the email address on your account." };
  }

  try {
    const res = await pyFetchNoSession<{ ok: boolean; delivered: boolean }>(
      "/api/py/reset-request",
      { method: "POST", body: JSON.stringify({ email }) },
    );

    if (!res.delivered) {
      // There is no way to send the code (the platform blocks SMTP and
      // no email API is configured yet). Say so in words meant for the
      // person reading them — an end user cannot set env vars, but they
      // can ask the owner, who can mint them a code by hand.
      return {
        stage: "request",
        error:
          "Email delivery isn't set up yet, so a code can't be sent " +
          "automatically. Ask the site owner to reset your password — " +
          "they can give you a reset code to enter below.",
      };
    }
  } catch (err) {
    if (err instanceof PyApiError) return { stage: "request", error: err.message };
    throw err;
  }

  // Deliberately identical whether or not the address has an account —
  // a different message here would let anyone test who is registered.
  return {
    stage: "verify",
    email,
    notice: `If an account exists for ${email}, a 6-digit code is on its way. It expires in 15 minutes.`,
  };
}

export async function confirmReset(
  prev: ResetState,
  formData: FormData,
): Promise<ResetState> {
  const email = String(formData.get("email") ?? prev.email ?? "").trim();
  const code = String(formData.get("code") ?? "").trim();
  const password = String(formData.get("new_password") ?? "");
  const confirm = String(formData.get("confirm_password") ?? "");

  if (password !== confirm) {
    return { stage: "verify", email, error: "Passwords do not match." };
  }

  try {
    await pyFetchNoSession("/api/py/reset-confirm", {
      method: "POST",
      body: JSON.stringify({ email, code, new_password: password }),
    });
  } catch (err) {
    if (err instanceof PyApiError) return { stage: "verify", email, error: err.message };
    throw err;
  }

  return { stage: "done", email };
}
