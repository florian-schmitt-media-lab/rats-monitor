// Browser-Lader fuer den zerlegten Explorer-Bestand (`/api/explorer-aktuell/
// [gebiet]/[teil]`, s. explorer-teile.ts): nur das Gebiet des Nutzers. Ohne
// React, damit er testbar bleibt.
//
// **Alle oder keiner.** Scheitert ein Teil, scheitert der Abruf — sichtbar,
// mit Wiederholen-Knopf. Ein still fehlender Teil liesse ein Zwoelftel des
// Bestands verschwinden, und die Trefferzahl laese sich wie ein Ergebnis.
//
// **Warmlauf.** Hat das Inline-Skript aus lib/vorladen.ts die Teile schon
// beim HTML-Parsen angefordert, uebernimmt der Lader diese Abrufe; einen
// gescheiterten holt er selbst noch einmal.
//
// **Modul-Cache statt Router-Cache.** Frueher hielt der Router-Cache
// (`staleTimes.static`) die vorgerenderte Seite samt Daten fuenf Minuten; ein
// Zurueck zum Explorer war sofort da. Diesen Dienst uebernimmt jetzt `sofort()`
// (synchroner Blick in den Cache beim Mounten, sonst springt die
// Scroll-Wiederherstellung auf die Hoehe des Platzhalters). Ein veralteter
// Stand wird sofort geliefert und im Hintergrund erneuert.

import { reportError } from "@/lib/error-reporting/reporter";
import { AKTUELL_TEILE, deuteTeil, teileZusammen, type AktuellDaten } from "./explorer-teile";
import type { GebietKey } from "./regionen";
import { nimmVorgeladen, verwirfVorgeladen as verwirfVorgeladenImFenster } from "./vorladen";

type Eintrag = { daten: AktuellDaten; geholt: number };
type Stand = { eintrag: Eintrag | null; laufend: Promise<AktuellDaten> | null };

export type AktuellLader = {
  hole(gebiet: GebietKey, ttlMs: number): Promise<AktuellDaten>;
  sofort(gebiet: GebietKey): AktuellDaten | null;
  verwerfen(): void;
};

export function erzeugeAktuellLader({
  fetchFn = (...a: Parameters<typeof fetch>) => fetch(...a),
  jetzt = Date.now,
  teile = AKTUELL_TEILE,
  basis = "/api/explorer-aktuell",
  melde = (err: unknown) => reportError(err, { bereich: "explorer-aktuell-hintergrund" }),
  vorgeladen = (url: string, ttlMs: number) => nimmVorgeladen(url, ttlMs),
  verwirfVorgeladen = () => verwirfVorgeladenImFenster(),
}: {
  fetchFn?: typeof fetch;
  jetzt?: () => number;
  teile?: number;
  basis?: string;
  melde?: (err: unknown) => void;
  vorgeladen?: (url: string, ttlMs: number) => Promise<unknown> | null;
  verwirfVorgeladen?: () => void;
} = {}): AktuellLader {
  // Je Gebiet ein eigener Stand: ein Wechsel ins Nachbargebiet und zurueck
  // soll das erste nicht neu laden.
  let staende = new Map<GebietKey, Stand>();
  const standVon = (gebiet: GebietKey): Stand => {
    let s = staende.get(gebiet);
    if (!s) staende.set(gebiet, (s = { eintrag: null, laufend: null }));
    return s;
  };

  async function holeRoh(gebiet: GebietKey, i: number): Promise<unknown> {
    const r = await fetchFn(`${basis}/${gebiet}/${i}`);
    if (!r.ok) throw new Error(`explorer-aktuell/${gebiet}/${i} HTTP ${r.status}`);
    return r.json();
  }

  function lade(gebiet: GebietKey, ttlMs: number): Promise<AktuellDaten> {
    const stand = standVon(gebiet);
    if (stand.laufend) return stand.laufend;
    const lauf = Promise.all(
      Array.from({ length: teile }, async (_, i) => {
        // Ein gescheiterter Warmlauf ist schon gemeldet (lib/vorladen.ts);
        // hier zaehlt nur, den Teil doch noch zu bekommen.
        const vor = vorgeladen(`${basis}/${gebiet}/${i}`, ttlMs);
        const roh = vor
          ? await vor.catch(() => holeRoh(gebiet, i))
          : await holeRoh(gebiet, i);
        const teil = deuteTeil(roh, teile, gebiet);
        if (!teil) {
          throw new Error(`explorer-aktuell/${gebiet}/${i}: unbrauchbare Antwort (Schema/Teilezahl/Gebiet?)`);
        }
        return teil;
      }),
    )
      .then((alle) => {
        const daten = teileZusammen(alle);
        // Nur schreiben, wenn dieser Lauf noch der gueltige ist — ein
        // `verwerfen()` dazwischen soll nicht von einem alten Lauf ueberholt
        // werden.
        if (stand.laufend === lauf) stand.eintrag = { daten, geholt: jetzt() };
        return daten;
      })
      .finally(() => {
        if (stand.laufend === lauf) stand.laufend = null;
      });
    stand.laufend = lauf;
    return lauf;
  }

  return {
    hole(gebiet, ttlMs) {
      const { eintrag, laufend } = standVon(gebiet);
      if (eintrag) {
        if (jetzt() - eintrag.geholt > ttlMs && !laufend) {
          lade(gebiet, ttlMs).catch(melde);
        }
        return Promise.resolve(eintrag.daten);
      }
      return lade(gebiet, ttlMs);
    },
    sofort(gebiet) {
      return staende.get(gebiet)?.eintrag?.daten ?? null;
    },
    verwerfen() {
      // Neue Map statt Leeren der Staende: ein noch laufender Abruf haelt
      // seinen alten Stand und schreibt ins Leere.
      staende = new Map();
      // Auch die Abrufe des Warmlaufs: sie stammen von vor dem Anlass des
      // Verwerfens (etwa einer auf „Heute" neu erzeugten Zusammenfassung).
      verwirfVorgeladen();
    },
  };
}

export const aktuellLader = erzeugeAktuellLader();
