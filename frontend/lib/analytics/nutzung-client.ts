// Was der Browser über seine eigene Nutzungs-Identität erfahren darf: sein
// Pseudonym (für das PostHog-Skript) und ob er ausgeschlossen ist. NODE-ONLY
// (`kennung.ts` rechnet mit `crypto`); ausgeliefert über `/api/auth/me`.
//
// Das Pseudonym ist dem Browser ohnehin bekannt (die Such-Kennung trägt es
// lesbar); eine Adresse steht hier nie.
import { istAusgeschlossen, istTestkonto } from "./ausschluss";
import { pseudonym } from "./kennung";

export type NutzungFuerClient = {
  pseudonym: string | null;
  ausgeschlossen: boolean;
  /** Test-Konto der Browser-Abnahme: ausgeschlossen, darf PostHog aber auf
   *  ausdrücklichen Schalter starten (`posthog-config.darfStarten`). */
  testkonto: boolean;
};

export function nutzungFuerClient(
  email: string | null | undefined,
  env: Record<string, string | undefined> = process.env,
): NutzungFuerClient {
  if (!email) return { pseudonym: null, ausgeschlossen: false, testkonto: false };
  const secret = (env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim();
  return {
    pseudonym: pseudonym(email, secret) || null,
    ausgeschlossen: istAusgeschlossen(email, env.ANALYTICS_AUSSCHLUSS_EMAILS ?? ""),
    testkonto: istTestkonto(email),
  };
}
