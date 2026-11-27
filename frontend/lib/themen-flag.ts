// Reine, testbare Zugangs-Regeln für die Themen-Beta: „Wer sieht die sichtbaren
// Einstiege (Header-Nav, Karten-Chips, PDF-Highlights)?"
//
// Bewusst OHNE Env-/Cookie-/Next-Bezug (die Werte werden reingereicht) — das
// Einsammeln macht lib/themen-access.ts. Gleiches Muster wie auth-allowlist.ts
// (rein) ↔ google-oauth.ts (Glue). Liegt NICHT in lib/entities.ts: das ist das
// Entitäten-Datenmodell und wird von Client-Components importiert.
//
// Zwei unabhängige Regeln, vom Aufrufer ODER-verknüpft:
//   themenUiGloballyOpen(...)  — für alle offen (Dev-Server, Go-Live-Schalter)
//   emailOnBetaAllowlist(...)  — nur für einzelne eingeloggte Adressen

import { isAllowedIdentity, splitList } from "./auth-allowlist";

/**
 * Ist die Themen-UI für ALLE offen? Auf dem Dev-Server (localhost) immer, in
 * Prod nur mit THEMEN_UI=1 — dem späteren Go-Live-Schalter.
 */
export function themenUiGloballyOpen(isDev: boolean, envFlag: string | undefined): boolean {
  if (isDev) return true;
  return envFlag === "1" || envFlag === "true";
}

/**
 * Steht diese (eingeloggte) Adresse auf der Beta-Allowlist? Case- und
 * whitespace-tolerant auf beiden Seiten, Match auf die volle Adresse.
 *
 * Bewusst NICHT an AUTH_ALLOWED_DOMAINS gekoppelt: dort darf sich die ganze
 * redaktion.example-Domain einloggen, die Themen-Beta ist auf einzelne Adressen eng.
 * Deshalb `domains: []` — es zählt allein die E-Mail-Liste.
 */
export function emailOnBetaAllowlist(
  email: string | null | undefined,
  allowedEmails: string[],
): boolean {
  if (!email) return false;
  // isAllowedIdentity erwartet eine bereits normalisierte Liste (s. splitList).
  return isAllowedIdentity(email, {
    domains: [],
    emails: splitList(allowedEmails.join(",")),
  });
}
