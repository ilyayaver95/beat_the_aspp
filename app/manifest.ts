import type { MetadataRoute } from "next";

/**
 * PWA manifest, served at /manifest.webmanifest.
 *
 * This is what lets Android install the app. iOS largely ignores it for
 * the icon — it reads <link rel="apple-touch-icon"> instead (see
 * layout.tsx) — but does honour `display` and `theme_color` on recent
 * versions, which is what removes the Safari chrome once the app is
 * launched from the home screen.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Beat the ASPP",
    short_name: "ASPP",
    description: "Portfolio tracking and stock analysis.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#070a14",
    theme_color: "#070a14",
    categories: ["finance", "productivity"],
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      {
        src: "/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
