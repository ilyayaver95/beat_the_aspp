"use client";

import Link from "next/link";
import { useActionState } from "react";

import { PasswordField } from "@/components/PasswordField";

import { registerUser, type RegisterState } from "./actions";

const field =
  "min-h-[48px] w-full rounded-ctl border border-line bg-app px-3.5 text-ink outline-none transition-colors focus:border-signal";
const submit =
  "min-h-[48px] w-full rounded-ctl bg-signal-fill font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99] disabled:opacity-50";

export function RegisterForm() {
  const [state, action, pending] = useActionState(
    registerUser,
    {} as RegisterState,
  );

  if (state.ok) {
    return (
      <div className="space-y-4">
        <p
          role="status"
          className="rounded-ctl border border-emerald-900/60 bg-emerald-950/40 px-3 py-2.5 text-body text-emerald-300"
        >
          Account <strong>{state.username}</strong> created. Sign in to get
          started.
        </p>
        <Link href="/login" className={`${submit} block text-center`}>
          Go to sign in
        </Link>
      </div>
    );
  }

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

      <div>
        <label htmlFor="username" className="mb-1.5 block text-caption font-medium text-muted">
          Username
        </label>
        <input
          id="username"
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          required
          minLength={3}
          maxLength={32}
          className={field}
        />
        <p className="mt-1.5 text-caption text-faint">
          3–32 characters: letters, digits, dot, underscore or hyphen.
        </p>
      </div>

      <div>
        <label htmlFor="email" className="mb-1.5 block text-caption font-medium text-muted">
          Email
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          className={field}
        />
        <p className="mt-1.5 text-caption text-faint">
          Used to reset your password. There is no other way back in.
        </p>
      </div>

      <PasswordField
        name="password"
        label="Password"
        autoComplete="new-password"
        minLength={6}
      />
      <PasswordField
        name="confirm_password"
        label="Confirm password"
        autoComplete="new-password"
        minLength={6}
      />

      <button type="submit" disabled={pending} className={submit}>
        {pending ? "Creating…" : "Create account"}
      </button>

      <p className="text-center text-body">
        <Link href="/login" className="text-muted transition-colors hover:text-ink">
          Already have an account? Sign in
        </Link>
      </p>
    </form>
  );
}
