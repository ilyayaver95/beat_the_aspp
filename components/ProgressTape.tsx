"use client";

/**
 * components/ProgressTape.tsx
 * ===========================
 * The amber tape — a 2px line across the top of the viewport whenever
 * the app is working (an analysis run, a scan). It is the design's one
 * signature: functional motion, in the signal colour, in one place.
 *
 * Indeterminate on purpose: an LLM run has no honest percentage, and a
 * fake one is worse than none. Under prefers-reduced-motion the global
 * rule freezes the slide and the tape reads as a static amber line —
 * still a "working" indicator, just a quiet one.
 */
export function ProgressTape({ active }: { active: boolean }) {
  if (!active) return null;
  return (
    <div
      role="progressbar"
      aria-label="Working"
      className="fixed inset-x-0 top-0 z-50 h-0.5 overflow-hidden"
    >
      <div
        className="h-full w-2/5 bg-signal"
        style={{ animation: "tape-slide 1.4s ease-in-out infinite" }}
      />
    </div>
  );
}
