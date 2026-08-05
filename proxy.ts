/**
 * proxy.ts
 * ========
 * Route gate — the Next.js equivalent of `require_login()` at
 * app.py:122, which stopped every Streamlit page for anonymous users.
 *
 * Named `proxy` rather than `middleware`: Next.js 16 deprecated the
 * middleware file convention in favour of this one.
 *
 * Everything is private except the login page and the auth endpoints,
 * so a new page is protected by default rather than by remembering to
 * add a guard.
 */
import { auth } from "@/auth";

export default auth((req) => {
  const { pathname } = req.nextUrl;

  const isPublic =
    pathname === "/login" ||
    // Recovery and signup are by definition reached without a session.
    pathname === "/forgot" ||
    pathname === "/register" ||
    // The manifest is a generated route, not a static file, so it hits
    // this gate. Redirecting it to /login breaks "Add to Home Screen".
    pathname === "/manifest.webmanifest" ||
    pathname.startsWith("/api/auth") ||
    // The Python API must pass through untouched. It does its own auth
    // with INTERNAL_API_SECRET, and a session redirect here would turn
    // an API call into an HTML login page. /api/index is the path the
    // Vercel rewrite actually delivers it on.
    pathname.startsWith("/api/py") ||
    pathname.startsWith("/api/index");

  if (!req.auth && !isPublic) {
    const url = new URL("/login", req.nextUrl.origin);
    url.searchParams.set("next", pathname);
    return Response.redirect(url);
  }
});

export const config = {
  // Skip Next internals and static assets; match everything else.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)"],
};
