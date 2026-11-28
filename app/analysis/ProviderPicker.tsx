"use client";

/**
 * app/analysis/ProviderPicker.tsx
 * ===============================
 * Provider tabs, the models each offers with a live status dot, the key
 * behind them, and — for Claude — how much prepaid credit is left.
 *
 * A provider without a key is no longer a greyed-out dead end: picking
 * it opens the key form right here, the key is checked against the
 * provider before it is saved, and on success the dots turn green and
 * the run button works. The Account page still edits the same keys.
 *
 * Rendered OUTSIDE the ticker <form>: the key and balance inputs have
 * forms of their own, and Enter in one of them must not start a run.
 */
import { useState, useTransition } from "react";

export type ModelStatus = {
  id: string;
  status: "available" | "deprecated" | "unavailable" | "unknown" | "nokey";
  detail: string;
  replacement: string | null;
};

export type Balance = {
  set: number;
  set_at: string;
  spent: number | null;
  left: number | null;
};

export type Provider = {
  id: string;
  label: string;
  note: string;
  models: string[];
  model_status?: ModelStatus[];
  key_state?: "ok" | "missing" | "rejected" | "unchecked";
  key_error?: string;
  key_url?: string;
  key_hint?: string;
  user_key: boolean;
  server_key: boolean;
  available: boolean;
  paid?: boolean;
  balance?: Balance | null;
};

const DOT: Record<ModelStatus["status"], string> = {
  available: "bg-gain",
  deprecated: "bg-signal",
  unavailable: "bg-loss",
  unknown: "bg-faint",
  nokey: "bg-faint",
};
const WORD: Record<ModelStatus["status"], string> = {
  available: "Ready",
  deprecated: "Deprecated",
  unavailable: "Unavailable",
  unknown: "Not checked",
  nokey: "Needs a key",
};

// What each model does in the Claude pipeline. The Claude client always
// runs both, so they are shown as roles rather than offered as a choice.
const CLAUDE_ROLE: Record<string, string> = {
  "claude-opus-5-5": "writes the synthesis",
  "claude-sonnet-5-5": "runs the three agents",
};

const field =
  "min-h-[40px] w-full rounded-ctl border border-line bg-app px-3 text-body text-ink outline-none transition-colors focus:border-signal";
const btn =
  "min-h-[40px] shrink-0 rounded-ctl bg-signal-fill px-4 text-caption font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99] disabled:opacity-50";
const link = "text-caption text-muted underline-offset-2 hover:text-ink hover:underline";

const usd = (n: number) =>
  `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function Dot({ s }: { s: ModelStatus["status"] }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-2 w-2 shrink-0 rounded-full ${DOT[s]}`}
    />
  );
}

/**
 * The model a run will use. An explicit pick wins; otherwise the first
 * model that is not known to be down — so a retired default is skipped
 * rather than sent. Claude ignores this (its pipeline fixes both models).
 */
export function effectiveModel(p: Provider | undefined, model: string): string {
  if (!p || p.id === "api") return "";
  if (model) return model;
  const ms = p.model_status ?? [];
  return (
    ms.find((m) => m.status === "available")?.id ??
    ms.find((m) => m.status !== "unavailable" && m.status !== "nokey")?.id ??
    ""
  );
}

/** One dot for the whole provider, from the state of its key. */
function providerDot(p: Provider): ModelStatus["status"] {
  if (p.key_state === "rejected") return "unavailable";
  if (!p.available) return "nokey";
  if (p.key_state === "unchecked") return "unknown";
  const ms = p.model_status ?? [];
  if (ms.some((m) => m.status === "available")) return "available";
  if (ms.some((m) => m.status === "deprecated")) return "deprecated";
  return ms.length ? "unavailable" : "unknown";
}

export function ProviderPicker({
  providers,
  onProviders,
  provider,
  onProvider,
  model,
  onModel,
}: {
  providers: Provider[];
  onProviders: (p: Provider[]) => void;
  provider: string;
  onProvider: (id: string) => void;
  model: string;
  onModel: (id: string) => void;
}) {
  const active = providers.find((p) => p.id === provider);

  return (
    <div className="space-y-3">
      <div
        data-tour="provider"
        role="tablist"
        aria-label="LLM provider"
        className="flex flex-wrap gap-1 rounded-ctl bg-app p-1"
      >
        {providers.map((p) => {
          const s = providerDot(p);
          return (
            <button
              key={p.id}
              type="button"
              role="tab"
              aria-selected={provider === p.id}
              onClick={() => {
                onProvider(p.id);
                onModel("");
              }}
              title={
                p.key_state === "rejected"
                  ? `${p.label} rejected the saved key — replace it below`
                  : p.available
                    ? p.user_key
                      ? "Using your own key"
                      : "Using the server's key"
                    : `No ${p.label} key yet — add one below`
              }
              className={`flex min-h-[34px] items-center gap-1.5 rounded-ctl px-3 text-caption transition-colors ${
                provider === p.id
                  ? "bg-raised font-medium text-ink"
                  : "text-faint hover:text-ink"
              }`}
            >
              <Dot s={s} />
              {p.label}
              <span className="opacity-60">{p.note}</span>
              {p.paid && p.balance?.left != null && (
                <span
                  className={`tnum ${p.balance.left <= 1 ? "text-loss" : "text-muted"}`}
                >
                  · ~{usd(p.balance.left)}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {active && (
        <ProviderPanel
          key={active.id}
          p={active}
          model={model}
          onModel={onModel}
          onProviders={onProviders}
        />
      )}
    </div>
  );
}

function ProviderPanel({
  p,
  model,
  onModel,
  onProviders,
}: {
  p: Provider;
  model: string;
  onModel: (id: string) => void;
  onProviders: (p: Provider[]) => void;
}) {
  const needsKey = !p.available || p.key_state === "rejected";
  const [editingKey, setEditingKey] = useState(false);
  const showKeyForm = p.id !== "local" && (needsKey || editingKey);
  const statuses: ModelStatus[] =
    p.model_status ??
    p.models.map((id) => ({ id, status: "unknown", detail: "", replacement: null }));
  const isClaude = p.id === "api";
  const selected = effectiveModel(p, model);

  return (
    <div className="rounded-ctl border border-line bg-app/60 p-3">
      {showKeyForm ? (
        <KeyForm
          p={p}
          onDone={(next) => {
            setEditingKey(false);
            onProviders(next);
          }}
          onCancel={needsKey ? undefined : () => setEditingKey(false)}
        />
      ) : (
        <>
          {statuses.length > 0 ? (
            <ul
              role={isClaude ? "list" : "radiogroup"}
              aria-label={`${p.label} models`}
              className="flex flex-wrap gap-1.5"
            >
              {statuses.map((m) => {
                const usable = m.status !== "unavailable" && m.status !== "nokey";
                const on = !isClaude && selected === m.id;
                const content = (
                  <>
                    <Dot s={m.status} />
                    <span className="font-medium">{m.id}</span>
                    {isClaude && CLAUDE_ROLE[m.id] && (
                      <span className="text-faint">{CLAUDE_ROLE[m.id]}</span>
                    )}
                    {m.status !== "available" && (
                      <span className="text-faint">· {WORD[m.status]}</span>
                    )}
                  </>
                );
                const cls = `flex min-h-[34px] items-center gap-1.5 rounded-ctl border px-2.5 text-caption transition-colors ${
                  on
                    ? "border-signal bg-signal-wash text-ink"
                    : "border-line text-muted"
                }`;
                return (
                  <li key={m.id} title={m.detail || WORD[m.status]}>
                    {isClaude ? (
                      <span className={cls}>{content}</span>
                    ) : (
                      <button
                        type="button"
                        role="radio"
                        aria-checked={on}
                        disabled={!usable}
                        onClick={() => onModel(m.id)}
                        className={`${cls} hover:bg-wash disabled:cursor-not-allowed disabled:opacity-45`}
                      >
                        {content}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-caption text-faint">
              {p.id === "local"
                ? "No models reported — is your server running?"
                : "No models listed."}
            </p>
          )}

          {/* The one thing worth reading when a dot is not green. */}
          {statuses
            .filter((m) => m.id === selected && m.status !== "available" && m.detail)
            .map((m) => (
              <p key={m.id} className="mt-2 text-caption text-muted">
                {m.detail}
                {m.replacement && m.status !== "unavailable" && (
                  <>
                    {" "}
                    <button
                      type="button"
                      onClick={() => onModel(m.replacement!)}
                      className="text-signal underline-offset-2 hover:underline"
                    >
                      Switch to {m.replacement}
                    </button>
                  </>
                )}
              </p>
            ))}

          <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-faint">
            {p.id === "local" ? (
              <a href="/account" className={link}>
                {p.available ? "Change endpoint" : "Set your endpoint"} on the Account page
              </a>
            ) : (
              <>
                <span>
                  {p.user_key
                    ? `Your key ${p.key_hint ?? ""}`
                    : "Using the server's key"}
                </span>
                <button type="button" onClick={() => setEditingKey(true)} className={link}>
                  {p.user_key ? "Replace" : "Use my own key"}
                </button>
                {p.user_key && <RemoveKey p={p} onDone={onProviders} />}
              </>
            )}
          </div>

          {p.paid && <BalanceRow p={p} onProviders={onProviders} />}
        </>
      )}
    </div>
  );
}

function KeyForm({
  p,
  onDone,
  onCancel,
}: {
  p: Provider;
  onDone: (next: Provider[]) => void;
  onCancel?: () => void;
}) {
  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(
    p.key_state === "rejected" ? (p.key_error || `${p.label} rejected the saved key.`) : null,
  );
  const [busy, start] = useTransition();

  function save(e: React.FormEvent) {
    e.preventDefault();
    if (!key.trim()) return;
    setError(null);
    start(async () => {
      try {
        const res = await fetch("/api/provider-key", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: p.id, key: key.trim() }),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        setKey("");
        onDone(body.providers);
      } catch (err) {
        setError((err as Error).message);
      }
    });
  }

  const free = !p.paid;
  return (
    <form onSubmit={save} className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <label htmlFor={`key-${p.id}`} className="text-caption font-medium text-ink">
          {p.key_state === "rejected"
            ? `Replace your ${p.label} key`
            : `Add your ${p.label} API key`}
        </label>
        {p.key_url && (
          <a href={p.key_url} target="_blank" rel="noreferrer" className={link}>
            Get a {free ? "free " : ""}key ↗
          </a>
        )}
      </div>
      <div className="flex gap-2">
        <div className="relative w-full">
          <input
            id={`key-${p.id}`}
            type={show ? "text" : "password"}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={p.id === "api" ? "sk-ant-…" : p.id === "groq" ? "gsk_…" : "AIza…"}
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            data-1p-ignore
            className={`${field} pr-14`}
          />
          <button
            type="button"
            onClick={() => setShow((v) => !v)}
            aria-pressed={show}
            className="absolute inset-y-0 right-0 px-3 text-micro text-faint hover:text-ink"
          >
            {show ? "Hide" : "Show"}
          </button>
        </div>
        <button type="submit" disabled={busy || !key.trim()} className={btn}>
          {busy ? "Checking…" : "Save & check"}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-caption text-loss">
          {error}
        </p>
      )}
      <p className="text-micro text-faint">
        Checked with {p.label} before saving, at no cost. Stored on your account
        {free ? "" : " — runs are billed to your Anthropic credit"}.
        {onCancel && (
          <>
            {" "}
            <button type="button" onClick={onCancel} className={link}>
              Cancel
            </button>
          </>
        )}
      </p>
    </form>
  );
}

function RemoveKey({ p, onDone }: { p: Provider; onDone: (next: Provider[]) => void }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, start] = useTransition();
  if (!confirm)
    return (
      <button type="button" onClick={() => setConfirm(true)} className={link}>
        Remove
      </button>
    );
  return (
    <span className="flex items-center gap-2">
      <span className="text-muted">
        Remove it{p.server_key ? " and use the server's key" : ""}?
      </span>
      <button
        type="button"
        disabled={busy}
        onClick={() =>
          start(async () => {
            const res = await fetch("/api/provider-key", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ provider: p.id, key: "" }),
            });
            if (res.ok) onDone((await res.json()).providers);
            setConfirm(false);
          })
        }
        className="text-caption text-loss underline-offset-2 hover:underline"
      >
        {busy ? "Removing…" : "Remove"}
      </button>
      <button type="button" onClick={() => setConfirm(false)} className={link}>
        Keep
      </button>
    </span>
  );
}

function BalanceRow({
  p,
  onProviders,
}: {
  p: Provider;
  onProviders: (p: Provider[]) => void;
}) {
  const b = p.balance ?? null;
  const [editing, setEditing] = useState(false);
  const [amount, setAmount] = useState(b ? String(b.left ?? b.set) : "");
  const [error, setError] = useState<string | null>(null);
  const [busy, start] = useTransition();

  function save(value: number | null) {
    setError(null);
    start(async () => {
      try {
        const res = await fetch("/api/anthropic-balance", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ amount: value }),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        // Patch just this provider: re-checking every key is not needed
        // to change a number.
        onProviders([{ ...p, balance: body.balance }]);
        setEditing(false);
      } catch (err) {
        setError((err as Error).message);
      }
    });
  }

  const since = b?.set_at
    ? new Date(b.set_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })
    : "";
  const pctLeft = b && b.left != null && b.set > 0 ? Math.max(0, Math.min(1, b.left / b.set)) : null;

  return (
    <div className="mt-3 border-t border-line pt-3">
      {editing ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const n = Number(amount);
            if (!amount.trim() || !Number.isFinite(n) || n < 0) {
              setError("Enter the dollar amount your console shows, e.g. 18.50.");
              return;
            }
            save(n);
          }}
          className="space-y-2"
        >
          <label htmlFor="claude-balance" className="block text-caption font-medium text-ink">
            Credit balance on your Anthropic console
          </label>
          <div className="flex gap-2">
            <div className="relative w-full max-w-[200px]">
              <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-faint">
                $
              </span>
              <input
                id="claude-balance"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))}
                placeholder="20.00"
                autoFocus
                className={`${field} tnum pl-7`}
              />
            </div>
            <button type="submit" disabled={busy} className={btn}>
              {busy ? "Saving…" : "Save"}
            </button>
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="min-h-[40px] px-2 text-caption text-muted hover:text-ink"
            >
              Cancel
            </button>
          </div>
          {error && (
            <p role="alert" className="text-caption text-loss">
              {error}
            </p>
          )}
          <p className="text-micro text-faint">
            Anthropic does not let an API key read its balance, so copy it from{" "}
            <a
              href="https://console.anthropic.com/settings/billing"
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-2 hover:text-ink"
            >
              Billing ↗
            </a>
            . Each Claude run here is then subtracted. Update it after a top-up.
            {b && (
              <>
                {" "}
                <button
                  type="button"
                  onClick={() => save(null)}
                  className="underline underline-offset-2 hover:text-ink"
                >
                  Stop tracking
                </button>
              </>
            )}
          </p>
        </form>
      ) : b ? (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <span className="text-caption text-muted">
              Credit left{" "}
              <strong
                className={`tnum text-body ${
                  b.left != null && b.left <= 1 ? "text-loss" : "text-ink"
                }`}
              >
                {b.left != null ? `~${usd(b.left)}` : "—"}
              </strong>
            </span>
            <span className="text-micro text-faint">
              {usd(b.set)} on {since}
              {b.spent != null && ` − ${usd(b.spent)} spent here`} ·{" "}
              <button
                type="button"
                onClick={() => {
                  setAmount(String(b.left ?? b.set));
                  setEditing(true);
                }}
                className="underline underline-offset-2 hover:text-ink"
              >
                Update
              </button>
            </span>
          </div>
          {pctLeft !== null && (
            <div
              className="h-1.5 overflow-hidden rounded-full bg-wash"
              role="meter"
              aria-label="Claude credit left"
              aria-valuemin={0}
              aria-valuemax={b.set}
              aria-valuenow={b.left ?? 0}
            >
              <div
                className={`h-full rounded-full ${pctLeft < 0.15 ? "bg-loss" : "bg-gain"}`}
                style={{ width: `${pctLeft * 100}%` }}
              />
            </div>
          )}
          {b.left != null && b.left <= 0 && (
            <p className="text-caption text-loss">
              Probably out of credit — top up on the Anthropic console, then update
              the balance.
            </p>
          )}
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setEditing(true)}
          className="text-caption text-muted underline-offset-2 hover:text-ink hover:underline"
        >
          + Track credit left on your Anthropic account
        </button>
      )}
    </div>
  );
}
