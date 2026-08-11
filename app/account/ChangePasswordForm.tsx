"use client";

import { useActionState } from "react";

import { PasswordField } from "@/components/PasswordField";

import { changePassword, type AccountState } from "./actions";

export function ChangePasswordForm() {
  const [state, action, pending] = useActionState(
    changePassword,
    {} as AccountState,
  );

  return (
    <form action={action} className="space-y-4">
      {state.error && (
        <p
          role="alert"
          className="rounded-ctl border border-loss/40 bg-loss/10 px-3 py-2.5 text-body text-loss"
        >
          {state.error}
        </p>
      )}
      {state.ok && (
        <p
          role="status"
          className="rounded-ctl border border-emerald-900/60 bg-emerald-950/40 px-3 py-2.5 text-body text-emerald-300"
        >
          {state.ok}
        </p>
      )}

      <PasswordField name="current_password" label="Current password" />
      <PasswordField
        name="new_password"
        label="New password"
        autoComplete="new-password"
        minLength={6}
      />
      <PasswordField
        name="confirm_password"
        label="Confirm new password"
        autoComplete="new-password"
        minLength={6}
      />

      <button
        type="submit"
        disabled={pending}
        className="min-h-[48px] w-full rounded-ctl bg-signal-fill font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99] disabled:opacity-50"
      >
        {pending ? "Updating…" : "Change password"}
      </button>
    </form>
  );
}
