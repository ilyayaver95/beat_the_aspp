"use client";

/**
 * app/account/SettingsForms.tsx
 * =============================
 * Bring-your-own API keys and Telegram alerts. Ports the two sidebar
 * expanders at app.py:220 and app.py:267.
 *
 * Stored values come back masked, so the inputs start empty and a blank
 * field means "leave alone" on load but "clear it" on save — spelled out
 * in the UI rather than left to guesswork.
 */
import { useState, useTransition } from "react";

export type Settings = {
  anthropic_key_set: boolean;
  anthropic_key_hint: string;
  groq_key_set: boolean;
  groq_key_hint: string;
  gemini_key_set: boolean;
  gemini_key_hint: string;
  telegram_configured: boolean;
  telegram_token_hint: string;
  telegram_chat_id: string;
  server_has_anthropic: boolean;
  server_has_groq: boolean;
  server_has_gemini: boolean;
  local_base_url: string;
  local_model: string;
};

const field =
  "min-h-[48px] w-full rounded-ctl border border-line bg-app px-3.5 text-ink outline-none transition-colors focus:border-signal";
const label = "mb-1.5 block text-caption font-medium text-muted";
const btn =
  "min-h-[44px] rounded-ctl bg-signal-fill px-4 font-medium text-signal-ink transition hover:bg-signal-press active:scale-[0.99] disabled:opacity-50";
const btnGhost =
  "min-h-[44px] rounded-ctl border border-line px-4 font-medium text-ink transition-colors hover:bg-wash disabled:opacity-50";

function Status({ msg }: { msg: { ok?: string; error?: string } | null }) {
  if (!msg) return null;
  if (msg.error)
    return (
      <p
        role="alert"
        className="rounded-ctl border border-loss/40 bg-loss/10 px-3 py-2.5 text-body text-loss"
      >
        {msg.error}
      </p>
    );
  return (
    <p
      role="status"
      className="rounded-ctl border border-gain/30 bg-gain/10 px-3 py-2.5 text-body text-gain"
    >
      {msg.ok}
    </p>
  );
}

export function SettingsForms({ initial }: { initial: Settings | null }) {
  const [settings, setSettings] = useState<Settings | null>(initial);
  const [anthropic, setAnthropic] = useState("");
  const [groq, setGroq] = useState("");
  const [gemini, setGemini] = useState("");
  const [localUrl, setLocalUrl] = useState(initial?.local_base_url ?? "");
  const [localModel, setLocalModel] = useState(initial?.local_model ?? "");
  // Models the endpoint reports at /v1/models. Probed on demand rather
  // than on load: the request goes out to the user's own machine, and a
  // sleeping server would stall this page for everyone else's settings.
  const [detected, setDetected] = useState<string[]>([]);
  const [detectMsg, setDetectMsg] = useState<
    { ok?: string; error?: string } | null
  >(null);
  const [tgToken, setTgToken] = useState("");
  const [tgChat, setTgChat] = useState(initial?.telegram_chat_id ?? "");
  // Keys the user asked to remove; sent as "" so the server clears them.
  const [cleared, setCleared] = useState<string[]>([]);
  const [msg, setMsg] = useState<{ ok?: string; error?: string } | null>(null);
  const [testMsg, setTestMsg] = useState<{ ok?: string; error?: string } | null>(
    null,
  );
  const [saving, startSave] = useTransition();
  const [testing, startTest] = useTransition();
  const [detecting, startDetect] = useTransition();

  function save() {
    setMsg(null);
    if (tgChat.trim() && !/^-?\d+$/.test(tgChat.trim())) {
      setMsg({
        error:
          "Telegram chat id must be a number. If your browser filled in a " +
          "username, clear the field and enter the numeric id.",
      });
      return;
    }
    startSave(async () => {
      try {
        // Send ONLY what was typed. A blank box means "I did not touch
        // this", not "delete it" — the server treats an absent field as
        // leave-alone, so omitting blanks preserves saved keys. Removing
        // one is the explicit Clear button.
        const payload: Record<string, string> = {
          // The chat id is visible and editable, so its current value is
          // always authoritative.
          telegram_chat_id: tgChat,
          // Endpoint and model are plain config, always shown, so the
          // current field value is always authoritative.
          local_base_url: localUrl,
          local_model: localModel,
        };
        if (anthropic.trim()) payload.anthropic_key = anthropic.trim();
        if (groq.trim()) payload.groq_key = groq.trim();
        if (gemini.trim()) payload.gemini_key = gemini.trim();
        if (tgToken.trim()) payload.telegram_bot_token = tgToken.trim();
        for (const k of cleared) payload[k] = "";

        const res = await fetch("/api/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        setSettings(body);
        setAnthropic("");
        setGroq("");
        setGemini("");
        setTgToken("");
        setCleared([]);
        setMsg({ ok: "Saved." });
      } catch (e) {
        setMsg({ error: (e as Error).message });
      }
    });
  }

  function test() {
    setTestMsg(null);
    startTest(async () => {
      try {
        const res = await fetch("/api/settings/telegram-test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ bot_token: tgToken, chat_id: tgChat }),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        setTestMsg({ ok: "Sent — check Telegram." });
      } catch (e) {
        setTestMsg({ error: (e as Error).message });
      }
    });
  }

  /**
   * Ask the endpoint what it has loaded, and offer the answer as chips.
   *
   * The URL in the box is sent rather than the saved one, so an endpoint
   * can be checked before it is committed — otherwise the only way to
   * learn a typo is to save it and watch an analysis fail.
   */
  function detect() {
    setDetectMsg(null);
    startDetect(async () => {
      try {
        const res = await fetch(
          `/api/local-models?base_url=${encodeURIComponent(localUrl.trim())}`,
        );
        const body = await res.json();
        if (!res.ok) throw new Error(body.error ?? `Failed (${res.status})`);
        setDetected(body.models ?? []);
        if (body.error) {
          setDetectMsg({ error: body.error });
        } else if (!body.models?.length) {
          setDetectMsg({
            error: "The server answered but has no chat model loaded.",
          });
        } else {
          setDetectMsg({
            ok: `${body.models.length} model${body.models.length === 1 ? "" : "s"} found — pick one below.`,
          });
        }
      } catch (e) {
        setDetected([]);
        setDetectMsg({ error: (e as Error).message });
      }
    });
  }

  return (
    <div className="space-y-4">
      {/* ── API keys ──────────────────────────────────────────── */}
      <section data-tour="keys" className="rounded-card border border-line bg-surface p-5">
        <h2 className="text-caption font-semibold tracking-wide text-muted uppercase">
          Your API keys
        </h2>
        <p className="mt-1.5 mb-4 text-caption leading-relaxed text-faint">
          Analyses use your key when one is set, so runs draw on your own
          quota instead of the server&apos;s. Leave blank to use the
          server&apos;s key.
        </p>

        <div className="space-y-3">
          <div>
            <label className={label} htmlFor="groq">
              Groq API key{" "}
              {settings?.groq_key_set ? (
                <span className="text-gain">· set {settings.groq_key_hint}</span>
              ) : settings?.server_has_groq ? (
                <span className="text-faint">· using the server&apos;s</span>
              ) : (
                <span className="text-signal">· none available</span>
              )}
              {settings?.groq_key_set && (
                <button
                  type="button"
                  onClick={() =>
                    setCleared((c) =>
                      c.includes("groq_key") ? c.filter((x) => x !== "groq_key") : [...c, "groq_key"],
                    )
                  }
                  className={`ml-2 text-caption underline-offset-2 hover:underline ${
                    cleared.includes("groq_key") ? "text-loss" : "text-faint"
                  }`}
                >
                  {cleared.includes("groq_key") ? "will be removed" : "remove"}
                </button>
              )}
            </label>
            <input
              id="groq"
              type="password"
              value={groq}
              onChange={(e) => setGroq(e.target.value)}
              placeholder="gsk_…"
              // Chrome ignores autocomplete="off" here and fills the
              // field from the saved site login; "new-password" is the
              // value it actually respects. Without it, saving stores
              // whatever the password manager injected.
              autoComplete="new-password"
              data-1p-ignore
              data-lpignore="true"
              className={field}
            />
            <p className="mt-1.5 text-caption text-faint">
              Free at console.groq.com/keys
            </p>
          </div>

          <div>
            <label className={label} htmlFor="gemini">
              Gemini API key{" "}
              {settings?.gemini_key_set ? (
                <span className="text-gain">
                  · set {settings.gemini_key_hint}
                </span>
              ) : settings?.server_has_gemini ? (
                <span className="text-faint">· using the server&apos;s</span>
              ) : (
                <span className="text-signal">· none available</span>
              )}
              {settings?.gemini_key_set && (
                <button
                  type="button"
                  onClick={() =>
                    setCleared((c) =>
                      c.includes("gemini_key") ? c.filter((x) => x !== "gemini_key") : [...c, "gemini_key"],
                    )
                  }
                  className={`ml-2 text-caption underline-offset-2 hover:underline ${
                    cleared.includes("gemini_key") ? "text-loss" : "text-faint"
                  }`}
                >
                  {cleared.includes("gemini_key") ? "will be removed" : "remove"}
                </button>
              )}
            </label>
            <input
              id="gemini"
              type="password"
              value={gemini}
              onChange={(e) => setGemini(e.target.value)}
              placeholder="AIza…"
              autoComplete="new-password"
              data-1p-ignore
              data-lpignore="true"
              className={field}
            />
            <p className="mt-1.5 text-caption text-faint">
              Free at aistudio.google.com/apikey
            </p>
          </div>

          <div>
            <label className={label} htmlFor="anthropic">
              Anthropic API key{" "}
              {settings?.anthropic_key_set ? (
                <span className="text-gain">
                  · set {settings.anthropic_key_hint}
                </span>
              ) : settings?.server_has_anthropic ? (
                <span className="text-faint">· using the server&apos;s</span>
              ) : (
                <span className="text-signal">· none available</span>
              )}
              {settings?.anthropic_key_set && (
                <button
                  type="button"
                  onClick={() =>
                    setCleared((c) =>
                      c.includes("anthropic_key") ? c.filter((x) => x !== "anthropic_key") : [...c, "anthropic_key"],
                    )
                  }
                  className={`ml-2 text-caption underline-offset-2 hover:underline ${
                    cleared.includes("anthropic_key") ? "text-loss" : "text-faint"
                  }`}
                >
                  {cleared.includes("anthropic_key") ? "will be removed" : "remove"}
                </button>
              )}
            </label>
            <input
              id="anthropic"
              type="password"
              value={anthropic}
              onChange={(e) => setAnthropic(e.target.value)}
              placeholder="sk-ant-…"
              autoComplete="new-password"
              data-1p-ignore
              data-lpignore="true"
              className={field}
            />
          </div>
        </div>
      </section>

      {/* ── Self-hosted model ─────────────────────────────────── */}
      <section data-tour="local-model" className="rounded-card border border-line bg-surface p-5">
        <h2 className="text-caption font-semibold tracking-wide text-muted uppercase">
          Local model{" "}
          {settings?.local_base_url && (
            <span className="text-gain normal-case">· configured</span>
          )}
        </h2>
        <p className="mt-1.5 mb-4 text-caption leading-relaxed text-faint">
          Any OpenAI-compatible server you run yourself — Bionic, LM Studio,
          llama.cpp, Ollama. Nothing leaves your machine and there is no API
          cost.
        </p>

        <div className="space-y-3">
          <div>
            <label className={label} htmlFor="localurl">
              Endpoint
            </label>
            <input
              id="localurl"
              value={localUrl}
              onChange={(e) => setLocalUrl(e.target.value)}
              placeholder="http://localhost:1234/v1"
              inputMode="url"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              autoComplete="off"
              data-1p-ignore
              className={field}
            />
            <p className="mt-1.5 text-caption text-faint">
              Include /v1. Find it in the app&apos;s server or API settings.
            </p>
          </div>

          <div>
            <label className={label} htmlFor="localmodel">
              Model name
            </label>
            <div className="flex gap-2">
              <input
                id="localmodel"
                list="local-model-options"
                value={localModel}
                onChange={(e) => setLocalModel(e.target.value)}
                placeholder="qwen/qwen3.5-9b"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                autoComplete="off"
                data-1p-ignore
                className={field}
              />
              <datalist id="local-model-options">
                {detected.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
              <button
                type="button"
                onClick={detect}
                disabled={detecting || !localUrl.trim()}
                className={`${btnGhost} shrink-0`}
              >
                {detecting ? "Checking…" : "Detect"}
              </button>
            </div>
            <p className="mt-1.5 text-caption text-faint">
              Exactly as the server reports it at /v1/models — Detect reads
              that list for you.
            </p>

            {detected.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {detected.map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setLocalModel(m)}
                    className={`rounded-ctl border px-2.5 py-1.5 text-caption transition-colors ${
                      localModel === m
                        ? "border-signal bg-signal-wash text-signal"
                        : "border-line text-muted hover:bg-wash"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            )}
            {detectMsg && (
              <div className="mt-2">
                <Status msg={detectMsg} />
              </div>
            )}
            <p className="mt-1.5 text-caption text-faint">
              Detected models are still only saved when you press Save.
            </p>
          </div>

          {/* text-signal, not a fixed amber: the raw palette class was
              light-amber text on an amber wash — unreadable on the light
              theme, where the signal token darkens itself. */}
          <p className="rounded-ctl border border-signal/25 bg-signal-wash px-3 py-2.5 text-caption leading-relaxed text-signal">
            A <strong>localhost</strong> address only works when you run the
            Streamlit app on the same machine as the model. This deployed app
            runs on Vercel&apos;s servers and cannot reach your device — for
            that it needs a publicly reachable URL, e.g. from a tunnel.
          </p>
        </div>
      </section>

      {/* ── Telegram ──────────────────────────────────────────── */}
      <section data-tour="telegram" className="rounded-card border border-line bg-surface p-5">
        <h2 className="text-caption font-semibold tracking-wide text-muted uppercase">
          Telegram alerts{" "}
          {settings?.telegram_configured && (
            <span className="text-gain normal-case">· configured</span>
          )}
        </h2>
        <p className="mt-1.5 mb-4 text-caption leading-relaxed text-faint">
          Buy and sell zone alerts go to your own private chat. Create a bot
          with @BotFather, then send it a message so it can reply.
        </p>

        <div className="space-y-3">
          <div>
            <label className={label} htmlFor="tgtoken">
              Bot token{" "}
              {settings?.telegram_token_hint && (
                <span className="text-gain">
                  · set {settings.telegram_token_hint}
                </span>
              )}
            </label>
            <input
              id="tgtoken"
              type="password"
              value={tgToken}
              onChange={(e) => setTgToken(e.target.value)}
              placeholder="123456789:ABCdef…"
              autoComplete="new-password"
              data-1p-ignore
              data-lpignore="true"
              className={field}
            />
          </div>

          <div>
            <label className={label} htmlFor="tgchat">
              Chat id
            </label>
            <input
              id="tgchat"
              name="telegram-chat-id"
              value={tgChat}
              onChange={(e) => setTgChat(e.target.value)}
              placeholder="123456789"
              inputMode="numeric"
              pattern="-?[0-9]+"
              autoComplete="off"
              data-1p-ignore
              data-lpignore="true"
              className={field}
            />
            <p className="mt-1.5 text-caption text-faint">
              A number, not a username — message @userinfobot to get yours.
            </p>
          </div>

          <button
            type="button"
            onClick={test}
            disabled={testing || !(tgChat && (tgToken || settings?.telegram_configured))}
            className={btnGhost}
          >
            {testing ? "Sending…" : "Send a test message"}
          </button>
          <Status msg={testMsg} />
        </div>
      </section>

      <div className="space-y-3">
        <Status msg={msg} />
        <button type="button" onClick={save} disabled={saving} className={`${btn} w-full`}>
          {saving ? "Saving…" : "Save settings"}
        </button>
        <p className="text-center text-caption leading-relaxed text-faint">
          Saved values are shown masked and never sent back to the browser.
          Leaving a box empty keeps the stored key; use “remove” to delete one.
        </p>
      </div>
    </div>
  );
}
