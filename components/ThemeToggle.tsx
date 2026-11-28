"use client";

/**
 * components/ThemeToggle.tsx
 * ==========================
 * Dark ↔ light. One button, an icon for the theme you would SWITCH TO.
 *
 * State lives on <html data-theme> + localStorage, mirroring the inline
 * head script that applies the choice before first paint — this
 * component only ever flips what that script established, so there is
 * no flash and no hydration mismatch.
 */
import { useCallback, useSyncExternalStore } from "react";

function subscribe(cb: () => void) {
  const obs = new MutationObserver(cb);
  obs.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  return () => obs.disconnect();
}

function getTheme() {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

export function ThemeToggle() {
  // useSyncExternalStore, not useState: the DOM attribute is the source
  // of truth (the head script set it before React existed), and the
  // server snapshot ("dark") keeps hydration deterministic.
  const theme = useSyncExternalStore(subscribe, getTheme, () => "dark");

  const flip = useCallback(() => {
    const next = getTheme() === "light" ? "dark" : "light";
    if (next === "light") {
      document.documentElement.dataset.theme = "light";
    } else {
      delete document.documentElement.dataset.theme;
    }
    try {
      localStorage.setItem("theme", next);
    } catch {
      /* private mode — the choice just won't persist */
    }
  }, []);

  return (
    <button
      type="button"
      onClick={flip}
      aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
      className="rounded-full p-2 text-muted transition-colors hover:bg-wash hover:text-ink"
    >
      {theme === "light" ? (
        // moon — you'd be switching to dark
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-5 w-5"
          aria-hidden="true"
        >
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z" />
        </svg>
      ) : (
        // sun — you'd be switching to light
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-5 w-5"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      )}
    </button>
  );
}
