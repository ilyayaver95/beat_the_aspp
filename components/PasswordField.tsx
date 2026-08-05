"use client";

/**
 * components/PasswordField.tsx
 * ============================
 * Password input with a show/hide toggle.
 *
 * The toggle is a real <button type="button"> — inside a form, a button
 * without an explicit type defaults to "submit", so revealing the
 * password would submit the form.
 *
 * aria-pressed announces the state to screen readers, and the label
 * changes with it, so the control does not rely on the icon alone.
 */
import { useId, useState } from "react";

export function PasswordField({
  name,
  label,
  autoComplete = "current-password",
  required = true,
  minLength,
}: {
  name: string;
  label: string;
  autoComplete?: string;
  required?: boolean;
  minLength?: number;
}) {
  const id = useId();
  const [visible, setVisible] = useState(false);

  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium text-ink-400">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          name={name}
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          required={required}
          minLength={minLength}
          className="min-h-[48px] w-full rounded-xl border border-white/10 bg-ink-950 px-3.5 pr-16 text-ink-100 outline-none transition-colors focus:border-brand-500"
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-pressed={visible}
          aria-label={visible ? "Hide password" : "Show password"}
          className="absolute inset-y-0 right-0 px-4 text-[13px] font-medium text-ink-500 transition-colors hover:text-ink-200"
        >
          {visible ? "Hide" : "Show"}
        </button>
      </div>
    </div>
  );
}
