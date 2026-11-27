// Server-Glue für den Themen-Beta-Zugang: liest Env + rm_user-Session und
// verknüpft die beiden reinen Regeln aus lib/themen-flag.ts (dort getestet).
// Hier steht bewusst keine Regel, nur das Einsammeln der Werte.

import { splitList } from "./auth-allowlist";
import { emailOnBetaAllowlist, themenUiGloballyOpen } from "./themen-flag";
import { getUserSession } from "./user-session";

/**
 * Sieht der aktuelle Request die Themen-Einstiege (Header-Nav, Karten-Chips,
 * PDF-Highlights)? Offen für: localhost, THEMEN_UI=1, oder eine eingeloggte
 * Adresse aus THEMEN_UI_EMAILS.
 */
export async function themenUiUnlockedForRequest(): Promise<boolean> {
  // Zuerst die globalen Schalter: sie brauchen keine Session, sparen also das
  // Cookie-Lesen und greifen auch, wenn der Login gar nicht konfiguriert ist.
  if (themenUiGloballyOpen(process.env.NODE_ENV === "development", process.env.THEMEN_UI)) {
    return true;
  }
  // Ohne Session-Secret gibt es keine Identität (getUserSession würfe).
  if (!process.env.USER_SESSION_SECRET) return false;

  const session = await getUserSession();
  return emailOnBetaAllowlist(session?.email, splitList(process.env.THEMEN_UI_EMAILS));
}
