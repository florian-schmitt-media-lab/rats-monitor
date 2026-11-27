// Cookie-Glue für das Nutzer-Session-Cookie (Server-only, next/headers + Env).
// Die reine Krypto liegt in lib/user-session-core.ts — siehe dort, warum sie
// getrennt ist (proxy.ts darf next/headers nicht importieren).

import { cookies } from "next/headers";
import { getAllowRules } from "./auth-rules";
import {
  SESSION_MAX_AGE_MS,
  USER_COOKIE,
  signSession,
  verifyAllowedSession,
  verifySession,
  type UserSession,
} from "./user-session-core";

// Re-Export, damit vorhandene Aufrufer (und der Test) unverändert bleiben.
export { signSession, verifySession, type UserSession };

function getSecret(): string {
  const secret = process.env.USER_SESSION_SECRET;
  if (!secret) throw new Error("USER_SESSION_SECRET environment variable is not set");
  return secret;
}

/** Setzt das Session-Cookie für den eingeloggten Nutzer. */
export async function setUserSessionCookie(
  session: UserSession,
  opts: { frei?: boolean } = {},
): Promise<void> {
  const token = signSession(session, getSecret(), Date.now(), opts);
  const cookieStore = await cookies();
  cookieStore.set(USER_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax", // "lax" (nicht "strict"): das Cookie muss auch beim
    // Redirect-Zurück vom Google-Callback mitgeschickt werden.
    path: "/",
    maxAge: Math.floor(SESSION_MAX_AGE_MS / 1000),
  });
}

/** Löscht das Session-Cookie (Logout). */
export async function clearUserSessionCookie(): Promise<void> {
  const cookieStore = await cookies();
  cookieStore.delete(USER_COOKIE);
}

/** Liest die aktuelle Session aus dem Cookie — oder null, wenn keine/ungültig. */
export async function getUserSession(): Promise<UserSession | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get(USER_COOKIE)?.value;
  if (!token) return null;
  return verifyAllowedSession(token, getSecret(), getAllowRules(), {
    maxAgeMs: SESSION_MAX_AGE_MS,
  });
}
