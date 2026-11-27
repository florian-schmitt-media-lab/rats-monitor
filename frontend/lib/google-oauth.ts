// Google-OAuth-Glue (Server-only). Nutzt die offizielle google-auth-library für
// den Token-Tausch + die kryptografische ID-Token-Prüfung; die eigentliche
// „darf dieser Nutzer rein?"-Entscheidung liegt rein/testbar in
// lib/auth-allowlist.ts. Wir holen NUR die E-Mail + den Namen — keine weiteren
// Scopes, kein Zugriff auf Google-Daten.
//
// Ablauf: buildAuthUrl → Google-Login → /callback ruft exchangeCodeForIdToken
// → verifyGoogleIdToken (Signatur, aud, nonce, email_verified) → Allowlist.

import { OAuth2Client } from "google-auth-library";
import { randomBytes } from "crypto";
import { isAllowedIdentity } from "./auth-allowlist";
import { getAllowRules } from "./auth-rules";

export type GoogleIdentity = { email: string; name: string };

// Nur diese drei non-sensitive Scopes → kein Google-Verifizierungs-Review nötig.
const SCOPES = ["openid", "email", "profile"];

// Kurzlebige Cookies für den Flow: state (CSRF) + nonce (Replay). Werden in
// /start gesetzt und in /callback gegengeprüft und gelöscht.
export const OAUTH_STATE_COOKIE = "rm_oauth_state";
export const OAUTH_NONCE_COOKIE = "rm_oauth_nonce";

/**
 * Die Callback-URL für DIESEN Request (Host aus den Proxy-Headern). So passt
 * sie automatisch für localhost:3106 (dev) und die Prod-Domain — beide sind in
 * der Google-Console als Redirect-URI registriert. Muss exakt matchen.
 */
export function callbackUri(request: Request): string {
  const h = request.headers;
  const host = h.get("x-forwarded-host") || h.get("host") || "localhost:3106";
  const proto =
    h.get("x-forwarded-proto") || (host.startsWith("localhost") ? "http" : "https");
  return `${proto}://${host}/api/auth/google/callback`;
}

function getClientId(): string {
  const id = process.env.GOOGLE_OAUTH_CLIENT_ID;
  if (!id) throw new Error("GOOGLE_OAUTH_CLIENT_ID is not set");
  return id;
}

function getClientSecret(): string {
  const secret = process.env.GOOGLE_OAUTH_CLIENT_SECRET;
  if (!secret) throw new Error("GOOGLE_OAUTH_CLIENT_SECRET is not set");
  return secret;
}

/** Ist der Google-Login konfiguriert? (Steuert, ob der Button erscheint.) */
export function isOAuthConfigured(): boolean {
  return Boolean(
    process.env.GOOGLE_OAUTH_CLIENT_ID && process.env.GOOGLE_OAUTH_CLIENT_SECRET,
  );
}

// Die Zugangs-Regeln liegen in lib/auth-rules.ts (auch der Proxy braucht sie).
export { getAllowRules };

/** Prüft eine E-Mail gegen die Env-Regeln. */
export function identityIsAllowed(email: string): boolean {
  return isAllowedIdentity(email, getAllowRules());
}

function newClient(redirectUri: string): OAuth2Client {
  return new OAuth2Client({
    clientId: getClientId(),
    clientSecret: getClientSecret(),
    redirectUri,
  });
}

/** Kryptografisch zufälliges Token für state (CSRF) und nonce (Replay). */
export function randomToken(): string {
  return randomBytes(32).toString("base64url");
}

/**
 * Die Google-Zustimmungs-URL, zu der der „Login mit Google"-Button leitet.
 * `state` (gegen CSRF) und `nonce` (gegen Token-Replay) werden vom Aufrufer
 * erzeugt, in kurzlebige Cookies gelegt und im Callback gegengeprüft.
 */
export function buildAuthUrl(
  redirectUri: string,
  state: string,
  nonce: string,
): string {
  return newClient(redirectUri).generateAuthUrl({
    access_type: "online",
    scope: SCOPES,
    state,
    nonce,
    prompt: "select_account",
    // include_granted_scopes hält den Consent minimal.
    include_granted_scopes: true,
  });
}

/** Tauscht den Authorization-Code gegen Tokens und liefert das ID-Token. */
export async function exchangeCodeForIdToken(
  code: string,
  redirectUri: string,
): Promise<string> {
  const { tokens } = await newClient(redirectUri).getToken(code);
  if (!tokens.id_token) {
    throw new Error("Google token response had no id_token");
  }
  return tokens.id_token;
}

/**
 * Verifiziert das ID-Token (Signatur via Google-JWKS, audience = unsere
 * Client-ID) und prüft nonce + email_verified. Wirft bei jedem Problem.
 * Gibt die verifizierte Identität zurück (E-Mail + Anzeigename).
 */
export async function verifyGoogleIdToken(
  idToken: string,
  expectedNonce: string,
): Promise<GoogleIdentity> {
  const ticket = await new OAuth2Client(getClientId()).verifyIdToken({
    idToken,
    audience: getClientId(),
  });
  const payload = ticket.getPayload();
  if (!payload) throw new Error("ID token had no payload");
  if (payload.nonce !== expectedNonce) {
    throw new Error("ID token nonce mismatch");
  }
  if (!payload.email || payload.email_verified !== true) {
    throw new Error("ID token email missing or unverified");
  }
  return { email: payload.email, name: payload.name || payload.email };
}
