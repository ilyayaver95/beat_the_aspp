"use client";

/**
 * components/QuoteButton.tsx
 * ==========================
 * The little chart icon that opens the live-quote popup for a ticker.
 *
 * Owns the modal itself so any list can drop one in beside a symbol
 * without threading open/close state through its parent.
 */
import { useState } from "react";

import { QuoteModal } from "@/components/QuoteModal";

export function QuoteButton({
  ticker,
  className = "",
}: {
  ticker: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        onClick={(e) => {
          // Rows and cards are themselves clickable; opening the quote
          // must not also trigger whatever is underneath.
          e.stopPropagation();
          e.preventDefault();
          setOpen(true);
        }}
        aria-label={`Live quote for ${ticker}`}
        title={`Live quote for ${ticker}`}
        className={`rounded-lg p-1.5 text-ink-500 transition-colors hover:bg-white/8 hover:text-brand-400 ${className}`}
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-4 w-4"
          aria-hidden="true"
        >
          <path d="M3 17.5 9 11l4 4 8-8.5M21 6.5h-4.5M21 6.5V11" />
        </svg>
      </button>
      {open && <QuoteModal ticker={ticker} onClose={() => setOpen(false)} />}
    </>
  );
}
