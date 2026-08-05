"use client";

import Link from "next/link";
import { useActionState } from "react";

import { PasswordField } from "@/components/PasswordField";

import { registerUser, type RegisterState } from "./actions";

const field =
  "min-h-[48px] w-full rounded-xl border border-white/10 bg-ink-950 px-3.5 text-ink-100 outline-none transition-colors focus:border-brand-500";
const submit =
  "min-h-[48px] w-full rounded-xl bg-brand-500 font-medium text-white transition hover:bg-brand-600 active:scale-[0.99] disabled:opacity-50";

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
          className="rounded-xl border border-emerald-900/60 bg-emerald-950/40 px-3 py-2.5 text-sm text-emerald-300"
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
          className="rounded-xl border border-red-900/60 bg-red-950/50 px-3 py-2.5 text-sm text-red-300"
        >
          {state.error}
        </p>
      )}

      <div>
        <label htmlFor="username" className="mb-1.5 block text-[13px] font-medium text-ink-400">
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
        <p className="mt-1.5 text-[12px] text-ink-500">
          3–32 characters: letters, digits, dot, underscore or hyphen.
        </p>
      </div>

      <div>
        <label htmlFor="email" className="mb-1.5 block text-[13px] font-medium text-ink-400">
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
        <p className="mt-1.5 text-[12px] text-ink-500">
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

      <p className="text-center text-sm">
        <Link href="/login" className="text-ink-400 transition-colors hover:text-ink-200">
          Already have an account? Sign in
        </Link>
      </p>
    </form>
  );
}
