// Signiertes Nutzer-Session-Cookie für den Google-Login (rm_user) — der REINE
// KERN. Trägt nur E-Mail + Anzeigename, mehr braucht das Tool nicht. Bewusst
// getrennt vom Feedback-Gate (rmfb_auth, lib/auth.ts): das ist ein geteiltes
// Passwort für den Admin-Bereich, DIES ist eine Per-Nutzer-Identität.
//
// **Warum eine eigene Datei:** Seit dem Login-Zwang (2026-08) prüft `proxy.ts`
// dieses Cookie bei JEDEM Aufruf. Der Proxy hat keinen Request-Kontext im Sinne
// von `next/headers` — ein Modul, das `cookies()` importiert, gehört dort nicht
// hinein. Hier steht deshalb nur Krypto und Parsen: DOM-frei, Env-frei,
// Next-frei und mit Vitest getestet (HMAC-Roundtrip, Tamper, Ablauf). Die
// Cookie-Glue liegt in lib/user-session.ts.

import { createHmac, timingSafeEqual } from "crypto";
import { type AllowRules, isAllowedIdentity } from "./auth-allowlist";

export type UserSession = { email: string; name: string };

// Payload-Form im Token: die Session + Ausstellungszeitpunkt (iat, ms).
// `frei` stempelt der Login-Callback, wenn die Adresse nur über eine
// Freischaltung aus dem privaten Bucket hereinkommt (lib/zugang-pruefung.ts):
// Proxy und getUserSession lesen keinen Bucket, der mitsignierte Stempel
// trägt die Entscheidung bis zum nächsten Login. Entzogen wird eine solche
// Freigabe deshalb erst mit dem nächsten Login oder per Secret-Rotation.
type SessionPayload = UserSession & { iat: number; frei?: true };

const USER_COOKIE = "rm_user";
const DAY_MS = 24 * 60 * 60 * 1000;
const SESSION_MAX_AGE_MS = 30 * DAY_MS; // 30 Tage angemeldet bleiben

function hmac(payloadB64: string, secret: string): string {
  return createHmac("sha256", secret).update(payloadB64).digest("base64url");
}

/**
 * Signiert eine Session zu einem kompakten Token `"<payload>.<sig>"`
 * (payload = base64url(JSON), sig = HMAC-SHA256(payload)). `issuedAtMs` wird
 * mitsigniert, damit verifySession den Ablauf prüfen kann.
 */
export function signSession(
  session: UserSession,
  secret: string,
  issuedAtMs: number,
  opts: { frei?: boolean } = {},
): string {
  const payload: SessionPayload = {
    email: session.email,
    name: session.name,
    iat: issuedAtMs,
    ...(opts.frei ? { frei: true as const } : {}),
  };
  const payloadB64 = Buffer.from(JSON.stringify(payload)).toString("base64url");
  return `${payloadB64}.${hmac(payloadB64, secret)}`;
}

/**
 * Prüft ein Token und gibt die Session zurück — oder null, wenn die Signatur
 * nicht passt, das Token kaputt ist oder es älter als `maxAgeMs` ist.
 */
export function verifySession(
  token: string,
  secret: string,
  opts: { maxAgeMs?: number; nowMs?: number } = {},
): UserSession | null {
  const geprueft = pruefeToken(token, secret, opts);
  return geprueft && { email: geprueft.email, name: geprueft.name };
}

function pruefeToken(
  token: string,
  secret: string,
  opts: { maxAgeMs?: number; nowMs?: number },
): (UserSession & { frei: boolean }) | null {
  if (!token || typeof token !== "string") return null;
  const dot = token.indexOf(".");
  if (dot <= 0 || dot === token.length - 1) return null;

  const payloadB64 = token.slice(0, dot);
  const sig = token.slice(dot + 1);

  const expected = hmac(payloadB64, secret);
  // Timing-sicherer Vergleich; unterschiedliche Längen sofort raus.
  const sigBuf = Buffer.from(sig);
  const expBuf = Buffer.from(expected);
  if (sigBuf.length !== expBuf.length || !timingSafeEqual(sigBuf, expBuf)) {
    return null;
  }

  let payload: SessionPayload;
  try {
    payload = JSON.parse(Buffer.from(payloadB64, "base64url").toString("utf8"));
  } catch {
    return null;
  }
  if (
    !payload ||
    typeof payload.email !== "string" ||
    typeof payload.name !== "string" ||
    typeof payload.iat !== "number"
  ) {
    return null;
  }

  if (opts.maxAgeMs != null) {
    const now = opts.nowMs ?? Date.now();
    if (now - payload.iat > opts.maxAgeMs) return null;
  }

  return {
    email: payload.email,
    name: payload.name,
    frei: payload.frei === true,
  };
}

/** Name des Session-Cookies. Eine Wahrheit für Glue und Proxy. */
/**
 * Wie `verifySession`, verlangt aber zusätzlich, dass die E-Mail der Session
 * nach den Login-Regeln zugangsberechtigt ist. Die EINE Prüfung für jeden
 * Leseweg der Session (Proxy und `getUserSession`).
 *
 * Bis 2026-09-23 prüfte die Cookie-Seite nur Signatur und Alter: ein korrekt
 * signiertes Cookie für eine Adresse außerhalb der Allowlist kam durch. Das
 * setzt das Secret voraus, aber genau dafür ist diese zweite Schranke da; und
 * eine aus der Allowlist gestrichene Domain verliert so sofort den Zugang statt
 * erst nach Ablauf der Cookie-Laufzeit.
 */
export function verifyAllowedSession(
  token: string,
  secret: string,
  rules: AllowRules,
  opts: {
    maxAgeMs?: number;
    nowMs?: number;
  } = {},
): UserSession | null {
  const t = pruefeToken(token, secret, opts);
  if (!t) return null;
  if (!(t.frei || isAllowedIdentity(t.email, rules))) return null;
  return { email: t.email, name: t.name };
}

export { USER_COOKIE, SESSION_MAX_AGE_MS };
