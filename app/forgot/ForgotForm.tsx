"use client";

/**
 * app/forgot/ForgotForm.tsx
 * =========================
 * Two-stage reset: ask for a code, then redeem it. Which stage shows is
 * driven by the server action's returned state, so a refresh cannot
 * strand someone halfway through.
 */
import Link from "next/link";
import { useActionState } from "react";

import { PasswordField } from "@/components/PasswordField";

import { confirmReset, requestCode, type ResetState } from "./actions";

const field =
  "min-h-[48px] w-full rounded-xl border border-white/10 bg-ink-950 px-3.5 text-ink-100 outline-none transition-colors focus:border-brand-500";
const submit =
  "min-h-[48px] w-full rounded-xl bg-brand-500 font-medium text-white transition hover:bg-brand-600 active:scale-[0.99] disabled:opacity-50";

function Alert({ kind, children }: { kind: "error" | "info"; children: string }) {
  const cls =
    kind === "error"
      ? "border-red-900 bg-red-950/60 text-red-300"
      : "border-white/10 bg-ink-950 text-ink-300";
  return (
    <p
      role={kind === "error" ? "alert" : "status"}
      className={`rounded-md border px-3 py-2 text-sm ${cls}`}
    >
      {children}
    </p>
  );
}

export function ForgotForm() {
  const [reqState, reqAction, reqPending] = useActionState(requestCode, {
    stage: "request",
  } as ResetState);

  const [confState, confAction, confPending] = useActionState(confirmReset, {
    stage: "verify",
  } as ResetState);

  // The confirm action owns the flow once it has run; before that the
  // request action decides whether we are still asking for an email.
  const state: ResetState =
    confState.stage === "done" || confState.error ? confState : reqState;

  if (state.stage === "done") {
    return (
      <div className="space-y-4">
        <Alert kind="info">
          Password updated. You can sign in with your new password now.
        </Alert>
        <Link href="/login" className={`${submit} block text-center`}>
          Back to sign in
        </Link>
      </div>
    );
  }

  if (state.stage === "verify") {
    return (
      <form action={confAction} className="space-y-4">
        {state.notice && <Alert kind="info">{state.notice}</Alert>}
        {state.error && <Alert kind="error">{state.error}</Alert>}

        <input type="hidden" name="email" value={state.email ?? ""} />

        <div>
          <label htmlFor="code" className="mb-1.5 block text-[13px] font-medium text-ink-400">
            6-digit code
          </label>
          <input
            id="code"
            name="code"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            maxLength={6}
            required
            className={`${field} tracking-[0.4em]`}
            placeholder="000000"
          />
        </div>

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

        <button type="submit" disabled={confPending} className={submit}>
          {confPending ? "Updating…" : "Set new password"}
        </button>

        <p className="text-center text-sm">
          <Link href="/login" className="text-ink-400 transition-colors hover:text-ink-200">
            Back to sign in
          </Link>
        </p>
      </form>
    );
  }

  return (
    <form action={reqAction} className="space-y-4">
      {state.error && <Alert kind="error">{state.error}</Alert>}

      <div>
        <label htmlFor="email" className="mb-1.5 block text-[13px] font-medium text-ink-400">
          Email address
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          className={field}
        />
      </div>

      <button type="submit" disabled={reqPending} className={submit}>
        {reqPending ? "Sending…" : "Send reset code"}
      </button>

      <p className="text-center text-sm">
        <Link href="/login" className="text-ink-400 transition-colors hover:text-ink-200">
          Back to sign in
        </Link>
      </p>
    </form>
  );
}
