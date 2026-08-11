import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

// Every financial figure is set in this face (see the tnum utility) —
// the ledger identity lives in the numerals.
const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

/**
 * Applies the saved theme BEFORE first paint. Runs as a blocking inline
 * script because doing this in React means one dark frame flashing on a
 * light-theme reload. No saved value = dark, the app's default.
 */
const THEME_INIT = `try{var t=localStorage.getItem("theme");if(t==="light")document.documentElement.dataset.theme="light"}catch(e){}`;

export const metadata: Metadata = {
  title: "Beat the ASPP",
  description: "Portfolio tracking and stock analysis.",
  applicationName: "Beat the ASPP",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [{ url: "/favicon-32.png", sizes: "32x32", type: "image/png" }],
    // iOS uses THIS for the home-screen icon and ignores the manifest's
    // icons array. It applies its own squircle mask, so the PNG is
    // square and unrounded.
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180" }],
  },
  appleWebApp: {
    capable: true,
    title: "ASPP",
    // Lets the page paint behind the status bar so the gradient reaches
    // the very top. Everything below is inset with env(safe-area-inset-*).
    statusBarStyle: "black-translucent",
  },
  // A portfolio behind a login has no business in search results.
  robots: { index: false, follow: false },
  formatDetection: { telephone: false, date: false, address: false, email: false },
};

export const viewport: Viewport = {
  themeColor: "#070a14",
  width: "device-width",
  initialScale: 1,
  // Required for env(safe-area-inset-*) to report real values on a
  // notched iPhone.
  viewportFit: "cover",
  // maximumScale is deliberately NOT set — locking zoom breaks
  // accessibility for anyone who needs to pinch in.
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // suppressHydrationWarning: the theme script legitimately mutates
    // <html data-theme> before React hydrates, and that one attribute
    // difference is expected, not a bug.
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
      </head>
      <body className="min-h-full">{children}</body>
    </html>
  );
}
