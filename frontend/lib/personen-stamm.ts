// Die paar Stammdaten, die die Seitenspalte der Heute-Ansicht zu einer
// beobachteten Person braucht: Foto, Fraktion, Kommune.
//
// WARUM ein eigenes Modul und nicht der Personen-Index selbst: Das Abo bringt
// nur Name und Kommunen mit (`abo_person.PersonAboDaten`), Foto und Fraktion
// stehen im 1.668 Einträge grossen `personen-index.json`. Der geht nicht in den
// Browser — die Heute-Ansicht lädt ihn heute gar nicht. Also wird serverseitig
// aus dem ohnehin gecachten Index genau der Ausschnitt geschnitten, den die
// Karte anzeigt (s. app/api/personen-stamm/route.ts).

import { isValidPersonId, type PersonIndexEntry } from "./personen";

export type PersonStamm = {
  foto: string | null;
  fraktion: string | null;
  kommune: string | null;
};

export type StammKarte = Record<string, PersonStamm>;

export function stammAusIndex(
  index: readonly PersonIndexEntry[],
  ids: readonly string[],
): StammKarte {
  const gesucht = new Set(ids);
  const karte: StammKarte = {};
  for (const e of index) {
    if (!gesucht.has(e.canonical_id)) continue;
    // Die angezeigte Kommune bestimmt die angezeigte Fraktion: Wer in zwei
    // Kommunen sitzt, sitzt dort in verschiedenen Fraktionen, und
    // `fraktionen[0]` ist die erstbeste, nicht die passende.
    const kommune = e.kommunen[0] ?? null;
    const jeKommune = kommune ? e.fraktion_je_kommune?.[kommune] : undefined;
    karte[e.canonical_id] = {
      foto: e.foto ?? null,
      fraktion: jeKommune ?? e.fraktionen[0] ?? null,
      kommune,
    };
  }
  return karte;
}

/**
 * Wie viele Personen eine Anfrage höchstens nachschlagen darf.
 *
 * Die Karte zeigt die eigenen Beobachtungen; das sind eine Handvoll. Der
 * Deckel ist keine Fachregel, sondern die Bremse gegen eine Anfrage, die den
 * halben Index einzeln erfragt.
 */
export const MAX_IDS = 100;

/**
 * Die Personen-Ids aus dem Query-Parameter `ids`.
 *
 * Gefiltert wird gegen `isValidPersonId` — dieselbe Prüfung wie beim Laden
 * eines Profils. Nicht wegen der Suche (die läuft über ein Set), sondern damit
 * die Route keine geratene Zeichenkette in ihre Antwort spiegelt.
 */
export function idsAusQuery(param: string | null): string[] {
  if (!param) return [];
  const gesehen = new Set<string>();
  for (const roh of param.split(",")) {
    const id = roh.trim();
    if (!isValidPersonId(id) || gesehen.has(id)) continue;
    gesehen.add(id);
    if (gesehen.size >= MAX_IDS) break;
  }
  return [...gesehen];
}
