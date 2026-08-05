import type { Metadata, Viewport } from "next";
import { Geist } from "next/font/google";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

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
  colorScheme: "dark",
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
    <html lang="en" className={`${geistSans.variable} h-full`}>
      <body className="min-h-full">{children}</body>
    </html>
  );
}
