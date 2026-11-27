// Server-Glue für den Prompt-Optimization-Loop-Zugang (Header-Button): liest
// Env + rm_user-Session und verknüpft die beiden reinen Regeln aus
// lib/themen-flag.ts. Die Regeln werden bewusst WIEDERVERWENDET statt kopiert:
// sie sind generisch ("global offen?" / "E-Mail auf Allowlist?") und dort
// bereits getestet (themen-flag.test.ts). Hier steht keine Regel, nur das
// Einsammeln der Werte — eigene Env-Vars, damit die Betas unabhängig
// voneinander schaltbar bleiben.

import { splitList } from "./auth-allowlist";
import { emailOnBetaAllowlist, themenUiGloballyOpen } from "./themen-flag";
import { getUserSession } from "./user-session";

/**
 * Sieht der aktuelle Request den "Prompt Optimization Loop"-Button im Header?
 * Offen für: localhost, PROMPT_LOOP_UI=1, oder eine eingeloggte Adresse aus
 * PROMPT_LOOP_EMAILS.
 */
export async function promptLoopUnlockedForRequest(): Promise<boolean> {
  // Zuerst die globalen Schalter: sie brauchen keine Session, sparen also das
  // Cookie-Lesen und greifen auch, wenn der Login gar nicht konfiguriert ist.
  if (themenUiGloballyOpen(process.env.NODE_ENV === "development", process.env.PROMPT_LOOP_UI)) {
    return true;
  }
  // Ohne Session-Secret gibt es keine Identität (getUserSession würfe).
  if (!process.env.USER_SESSION_SECRET) return false;

  const session = await getUserSession();
  return emailOnBetaAllowlist(session?.email, splitList(process.env.PROMPT_LOOP_EMAILS));
}
