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
    const res = await pyFetchNoSession<{
      ok: boolean;
      delivered: boolean;
      relayed?: boolean;
    }>("/api/py/reset-request", {
      method: "POST",
      body: JSON.stringify({ email }),
    });

    if (!res.delivered && res.relayed) {
      // No email transport, but the request was relayed to the site
      // owner, who sends the code personally. Same message whether or
      // not the address has an account — no enumeration.
      return {
        stage: "verify",
        email,
        notice:
          "Your request was sent to the site owner for approval. If an " +
          `account exists for ${email}, you'll receive a 6-digit code ` +
          "from them shortly — enter it below with your new password.",
      };
    }

    if (!res.delivered) {
      // No transport at all — the owner has to be contacted by hand.
      return {
        stage: "request",
        error:
          "Password reset isn't available automatically right now. " +
          "Contact the site owner directly — they can give you a reset " +
          "code to enter here.",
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
