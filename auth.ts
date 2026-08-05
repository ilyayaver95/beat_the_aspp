/**
 * auth.ts
 * =======
 * Auth.js v5 configuration.
 *
 * Authenticates against the EXISTING `users` table, so accounts created
 * in the Streamlit app keep working with no password reset. Python wrote
 * those hashes with bcrypt ($2b$12$…); bcryptjs verifies that format
 * unchanged.
 *
 * Sessions are JWTs — no session table, which matters on serverless
 * where a DB round-trip per request is pure latency.
 *
 * Google sign-in is deliberately not wired up yet. The `google_sub`
 * column is already there for it (auth_db.py:33); adding the provider
 * later needs an OAuth client whose redirect URI points at the deployed
 * domain, which is why it waits until the app is up.
 */
import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";
import bcrypt from "bcryptjs";

import { pool } from "@/lib/db";

type DbUser = {
  id: number;
  username: string;
  password_hash: string | null;
  email: string | null;
};

export const { handlers, signIn, signOut, auth } = NextAuth({
  session: { strategy: "jwt" },
  pages: { signIn: "/login" },
  trustHost: true,
  providers: [
    Credentials({
      credentials: {
        username: { label: "Username", type: "text" },
        password: { label: "Password", type: "password" },
      },
      async authorize(credentials) {
        const rawUsername = credentials?.username;
        const password = credentials?.password;
        if (typeof rawUsername !== "string" || typeof password !== "string") {
          return null;
        }

        // auth_db._normalize_username() lowercases and trims before
        // storing. Match that here or existing logins silently fail.
        const username = rawUsername.trim().toLowerCase();
        if (!username || !password) return null;

        const { rows } = await pool.query<DbUser>(
          `SELECT id, username, password_hash, email
             FROM users
            WHERE username = $1
            LIMIT 1`,
          [username],
        );
        const user = rows[0];

        // Google-only accounts have a NULL password_hash. Compare anyway
        // against a dummy hash so a missing user and a passwordless user
        // take the same time — otherwise response timing reveals which
        // usernames exist.
        const hash =
          user?.password_hash ??
          "$2b$12$0000000000000000000000000000000000000000000000000000";
        const ok = await bcrypt.compare(password, hash);

        if (!user || !user.password_hash || !ok) return null;

        await pool.query(`UPDATE users SET last_login = NOW() WHERE id = $1`, [
          user.id,
        ]);

        return {
          id: String(user.id),
          name: user.username,
          email: user.email ?? undefined,
        };
      },
    }),
  ],
  callbacks: {
    async jwt({ token, user }) {
      // Runs only at sign-in. Pin the numeric users.id onto the token so
      // every later request knows which rows belong to the caller.
      if (user?.id) token.userId = Number(user.id);
      return token;
    },
    async session({ session, token }) {
      if (token.userId) {
        session.user.id = String(token.userId);
      }
      return session;
    },
  },
});
