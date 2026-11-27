// Rückmeldung aus der Storyalarm-Mail: die TS-Hälfte von
// `analytics_pseudonym.storyalarm_token`. Signiert wird nur in Python (Mail),
// geprüft nur hier (`/api/storyalarm/rueckmeldung`). Gleiches Secret und
// gleiches Format wie das Klick-Token (lib/analytics/klick-token.ts), eigenes
// Präfix `storyalarm:`, damit kein anderes Artefakt hier gilt.
//
// Warum die Route vor dem Login liegt und trotzdem nichts preisgibt: das Token
// kann genau ein Urteil einer Person zu einem Fund setzen, sonst nichts; der
// Fund selbst liegt hinter dem Login. Kein Ablauf, wie beim Klick-Token.
//
// Link-Scanner (Outlook Safe Links, Virenscanner) rufen Mail-Links ungefragt
// auf. Geschrieben wird deshalb nur bei echter Navigation eines Menschen
// (`Sec-Fetch-User: ?1` und `Sec-Fetch-Dest: document`); sonst landet der
// Aufruf auf der Fundseite, die die Einschätzung zum Bestätigen anbietet.

import { pruefeSigniert } from "./analytics/kennung";
import { isValidFundId } from "./storyalarm-id";
import { istUrteil } from "./storyalarm-nutzer";
import type { UrteilWert } from "./storyalarm";

export type StoryalarmNutzlast = {
  fund: string;
  urteil: UrteilWert;
  /** HMAC-Schlüssel der normierten Adresse = Dateiname des Nutzerzustands
   *  (lib/storyalarm-nutzer-store.ts `nutzerSchluessel`); ohne Secret nicht umkehrbar. */
  schluessel: string;
  /** Pseudonym fürs Zählwerk, oder null. */
  nutzer: string | null;
};

export function pruefeStoryalarmToken(token: string | null | undefined, secret: string): StoryalarmNutzlast | null {
  const daten = pruefeSigniert(token, secret, "storyalarm:");
  if (!daten || typeof daten !== "object") return null;
  const { f, u, h, n } = daten as Record<string, unknown>;
  if (!isValidFundId(f) || !istUrteil(u)) return null;
  if (typeof h !== "string" || !/^[0-9a-f]{64}$/.test(h)) return null;
  return { fund: f, urteil: u, schluessel: h, nutzer: typeof n === "string" && n ? n : null };
}

export type Abruf = { secFetchUser?: string | null; secFetchDest?: string | null };

export type Entscheidung = { schreiben: boolean; ziel: string; daten: StoryalarmNutzlast | null };

/**
 * Was die Route tut. Das Ziel entsteht nur aus der geprüften Fund-Id, nie aus
 * einer Eingabe: kein Open Redirect. Ungültig heißt: zur Liste.
 */
export function rueckmeldungEntscheiden(token: string | null | undefined, secret: string, abruf: Abruf): Entscheidung {
  const daten = pruefeStoryalarmToken(token, secret);
  if (!daten) return { schreiben: false, ziel: "/storyalarm", daten: null };
  const mensch = abruf.secFetchUser === "?1" && abruf.secFetchDest === "document";
  const status = mensch ? "gespeichert" : "bestaetigen";
  return {
    schreiben: mensch,
    ziel: `/storyalarm/${daten.fund}?rm=${daten.urteil}&rm_status=${status}`,
    daten,
  };
}
