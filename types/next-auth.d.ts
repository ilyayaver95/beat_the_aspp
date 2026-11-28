/**
 * types/next-auth.d.ts
 * ====================
 * Widen Auth.js's built-in types with the numeric users.id carried on
 * the token and session, so `session.user.id` type-checks.
 */
import "next-auth";
import "next-auth/jwt";

declare module "next-auth" {
  interface Session {
    user: {
      id: string;
      name?: string | null;
      email?: string | null;
      image?: string | null;
    };
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    userId?: number;
  }
}
