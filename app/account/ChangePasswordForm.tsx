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
          className="rounded-xl border border-red-900/60 bg-red-950/50 px-3 py-2.5 text-sm text-red-300"
        >
          {state.error}
        </p>
      )}
      {state.ok && (
        <p
          role="status"
          className="rounded-xl border border-emerald-900/60 bg-emerald-950/40 px-3 py-2.5 text-sm text-emerald-300"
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
        className="min-h-[48px] w-full rounded-xl bg-brand-500 font-medium text-white transition hover:bg-brand-600 active:scale-[0.99] disabled:opacity-50"
      >
        {pending ? "Updating…" : "Change password"}
      </button>
    </form>
  );
}
