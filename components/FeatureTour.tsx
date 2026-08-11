"use client";

/**
 * components/FeatureTour.tsx
 * ==========================
 * The "Explain" walkthrough: press the button, and each feature on the
 * current page is spotlighted in turn with a short note, Next, and Exit.
 *
 * Hand-rolled rather than a tour library: the whole job is "measure an
 * element, dim everything else, place a card next to it", and a library
 * would bring its own styling system to fight with the tokens.
 *
 * Anchors are data-tour attributes on real elements, looked up at START
 * time — a step whose element is not in the page (empty portfolio, no
 * favourites yet) is silently skipped, so the tour always fits what the
 * user actually sees.
 *
 * The spotlight is one div with an enormous box-shadow: the shadow is
 * the dimming layer and the div's outline is the highlight, so there is
 * no SVG mask to keep in sync. A separate full-screen catcher underneath
 * exits on click; Escape exits; arrow keys navigate.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { usePathname } from "next/navigation";

type Step = { target: string; title: string; body: string };

const TOURS: Record<string, Step[]> = {
  "/": [
    {
      target: "portfolio-card",
      title: "Your portfolio",
      body: "Live total value and how far you are up or down, right on the front page. Tap the card to manage holdings, trades and cash.",
    },
    {
      target: "analysis-card",
      title: "AI research",
      body: "Three agents — technical, fundamental and sentiment — study any ticker and merge into one verdict with a score out of 10.",
    },
    {
      target: "account-link",
      title: "Your account",
      body: "Change your password, plug in your own AI keys, or set up Telegram alerts.",
    },
    {
      target: "theme",
      title: "Light or dark",
      body: "The whole app switches between a dark terminal look and a white page. Your choice is remembered on this device.",
    },
  ],
  "/portfolio": [
    {
      target: "hero",
      title: "Portfolio value",
      body: "The headline number: everything you hold plus free cash, marked to live prices, with total gain since your starting point.",
    },
    {
      target: "tiles",
      title: "The breakdown",
      body: "Invested, free cash, unrealized and realized P&L — the four numbers behind the headline.",
    },
    {
      target: "positions",
      title: "Open positions",
      body: "Every holding with cost, live price and P&L. The little chart icon next to a ticker opens a live quote that refreshes while you watch.",
    },
    {
      target: "trade-picture",
      title: "Trade picture",
      body: "Your buys and sells drawn on the price chart, so you can see how your timing actually looked.",
    },
    {
      target: "add",
      title: "Record activity",
      body: "Add trades and cash transfers here — totals, positions and history all recompute instantly.",
    },
    {
      target: "history",
      title: "History",
      body: "Every trade and transfer, editable in place. Fix a typo or delete a row and the whole portfolio updates.",
    },
  ],
  "/analysis": [
    {
      target: "run",
      title: "Analyse any ticker",
      body: "Type a symbol and press Analyse. Three AI agents research it — takes a minute or two — and you get a full report with a verdict.",
    },
    {
      target: "provider",
      title: "Choose your AI",
      body: "Run analyses on free tiers (Groq, Gemini), Claude, or a model on your own machine. Add your own keys in Account to use your own quota.",
    },
    {
      target: "watchlist",
      title: "Your watchlist",
      body: "Saved tickers with their last verdict, score and a live price. Tap any card to reopen its full report.",
    },
    {
      target: "scan",
      title: "Scan all",
      body: "Re-analyses every ticker on the watchlist in one pass, so the whole board is fresh at once.",
    },
  ],
  "/account": [
    {
      target: "password",
      title: "Change password",
      body: "Needs your current password. Note: there is no automatic email reset yet, so keep it somewhere safe.",
    },
    {
      target: "keys",
      title: "Your own AI keys",
      body: "Paste keys from Groq, Google or Anthropic and analyses draw on your quota instead of the server's. Stored per account, shown masked.",
    },
    {
      target: "local-model",
      title: "Local model",
      body: "Point the app at LM Studio, Ollama or any OpenAI-compatible server on your machine — private and free.",
    },
    {
      target: "telegram",
      title: "Telegram alerts",
      body: "A bot token and chat id here gets you buy/sell zone alerts in your own private chat.",
    },
  ],
};

const CARD_W = 320;
const CARD_EST_H = 190;

export function FeatureTour() {
  const pathname = usePathname();
  const steps = TOURS[pathname];
  const [live, setLive] = useState<Step[]>([]);
  const [idx, setIdx] = useState<number | null>(null);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const targetRef = useRef<Element | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  const stop = useCallback(() => {
    setIdx(null);
    setRect(null);
    targetRef.current = null;
  }, []);

  const start = useCallback(() => {
    if (!steps) return;
    // Only steps whose element is actually in the page right now.
    const present = steps.filter((s) =>
      document.querySelector(`[data-tour="${s.target}"]`),
    );
    if (present.length === 0) return;
    setLive(present);
    setIdx(0);
  }, [steps]);

  // Measure the current step's element. behavior:"auto" so the scroll is
  // instant — no measurement race, and nothing for reduced-motion users
  // to opt out of.
  useEffect(() => {
    if (idx === null) return;
    const step = live[idx];
    const el = document.querySelector(`[data-tour="${step.target}"]`);
    if (!el) {
      stop();
      return;
    }
    targetRef.current = el;
    el.scrollIntoView({ block: "center", behavior: "auto" });
    const measure = () => {
      if (targetRef.current) setRect(targetRef.current.getBoundingClientRect());
    };
    // Synchronous on purpose: scrollIntoView with behavior:"auto" has
    // already finished by the next line, so the rect is correct NOW.
    // The rAF version of this never ran in occluded windows — Chrome
    // throttles rAF to zero there — leaving the tour active but blank.
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [idx, live, stop]);

  // Keyboard, focus, and scroll lock while the tour is open.
  useEffect(() => {
    if (idx === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") stop();
      if (e.key === "ArrowRight") setIdx((i) => (i !== null && i < live.length - 1 ? i + 1 : i));
      if (e.key === "ArrowLeft") setIdx((i) => (i !== null && i > 0 ? i - 1 : i));
    };
    document.addEventListener("keydown", onKey);
    cardRef.current?.focus();
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [idx, live.length, stop]);

  if (!steps) return null;

  // Card placement: below the target when there is room, else above,
  // horizontally clamped to the viewport.
  let cardTop = 0;
  let cardLeft = 0;
  if (rect) {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const below = rect.bottom + 12;
    cardTop = below + CARD_EST_H <= vh ? below : Math.max(12, rect.top - 12 - CARD_EST_H);
    cardLeft = Math.min(Math.max(12, rect.left), Math.max(12, vw - CARD_W - 12));
  }

  const step = idx !== null ? live[idx] : null;
  const last = idx !== null && idx === live.length - 1;

  return (
    <>
      <button
        type="button"
        onClick={start}
        aria-label="Explain this page"
        className="flex items-center gap-1.5 rounded-full p-2 text-muted transition-colors hover:bg-wash hover:text-ink lg:px-3"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          className="h-5 w-5"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M9.2 9a2.8 2.8 0 1 1 3.9 2.6c-.8.35-1.1.9-1.1 1.9" />
          <path d="M12 17h.01" />
        </svg>
        <span className="hidden text-caption font-medium lg:inline">Explain</span>
      </button>

      {step !== null && rect !== null &&
        createPortal(
          <div className="fixed inset-0 z-[60]">
            {/* Click anywhere outside the card to leave the tour. */}
            <div
              role="presentation"
              className="absolute inset-0"
              onClick={stop}
            />
            {/* Spotlight: the giant shadow IS the dimming layer. */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute rounded-ctl border-2 border-signal"
              style={{
                top: rect.top - 6,
                left: rect.left - 6,
                width: rect.width + 12,
                height: rect.height + 12,
                boxShadow: "0 0 0 9999px rgba(0,0,0,0.62)",
              }}
            />
            <div
              ref={cardRef}
              tabIndex={-1}
              role="dialog"
              aria-modal="true"
              aria-label={step.title}
              className="absolute rounded-card border border-line bg-surface p-4 shadow-2xl outline-none"
              style={{ top: cardTop, left: cardLeft, width: CARD_W, maxWidth: "calc(100vw - 24px)" }}
            >
              <p className="text-micro font-medium tracking-wide text-signal uppercase">
                {(idx ?? 0) + 1} of {live.length}
              </p>
              <h2 className="mt-1 text-heading font-semibold text-ink">{step.title}</h2>
              <p className="mt-1.5 text-caption leading-relaxed text-muted">{step.body}</p>
              <div className="mt-3.5 flex items-center justify-between">
                <button
                  type="button"
                  onClick={stop}
                  className="rounded-ctl px-2.5 py-1.5 text-caption text-faint transition-colors hover:bg-wash hover:text-ink"
                >
                  Exit
                </button>
                <div className="flex items-center gap-2">
                  {idx !== null && idx > 0 && (
                    <button
                      type="button"
                      onClick={() => setIdx((i) => (i ?? 1) - 1)}
                      className="rounded-ctl border border-line px-3 py-1.5 text-caption font-medium text-ink transition-colors hover:bg-wash"
                    >
                      Back
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => (last ? stop() : setIdx((i) => (i ?? 0) + 1))}
                    className="rounded-ctl bg-signal-fill px-3.5 py-1.5 text-caption font-medium text-signal-ink transition hover:bg-signal-press"
                  >
                    {last ? "Done" : "Next"}
                  </button>
                </div>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
