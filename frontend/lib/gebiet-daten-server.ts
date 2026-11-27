// Die Aggregate der Gebiets-Auswahl, serverseitig gerechnet und gecacht.
//
// EINE Wahrheit für zwei Aufrufer: die Seite `/gebiet` (Server-Component) und
// die Route `/api/gebiet-daten`, aus der sich das Vollbild-Modal bedient. Weil
// beide denselben Modul-Cache benutzen, kostet das Modal keinen zweiten Durchlauf
// über die beiden rund 6 MB großen Indexe — wer die Seite besucht hat, füllt den
// Cache für das Modal mit und umgekehrt.
//
// Gleiches Cache-Muster und gleiche Begründung wie in `lib/explorer-data.ts`:
// Das Ergebnis darf nicht in Nexts Data Cache (harte 2-MB-Grenze). Es hängt an
// keinem Nutzer — jeder sieht dieselben Zahlen je Kommune, nur die Summe
// unterscheidet sich, und die bildet der Browser.

import { after } from "next/server";
import { getExplorerData } from "@/lib/explorer-data";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { kommunenAus } from "@/lib/kommunen-liste";
import { wirkungProKommune } from "@/lib/gebiet-wirkung";
import { erfassungProKommune } from "@/lib/erfassungszeitraum";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { cacheGueltig, type CacheEintrag, type GebietsDaten } from "@/lib/gebiet-daten";

const TTL_MS = Number(process.env.EXPLORER_REVALIDATE || 300) * 1000;

let cache: (CacheEintrag & { daten: GebietsDaten }) | null = null;
/** Der laufende Neurechen-Lauf, mit dem Tag, für den er rechnet. */
let laufend: { tag: string; p: Promise<GebietsDaten> } | null = null;

/** Der heutige Kalendertag in Berlin (`YYYY-MM-DD`). */
export function heuteInBerlin(): string {
  return new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: "Europe/Berlin",
  }).format(new Date());
}

/**
 * Kommunen-Liste + Wirkungszahlen je Kommune, aus dem Cache oder frisch.
 *
 * Stale-while-revalidate innerhalb des Tages: Ein Neurechnen heißt, beide
 * Indexe (zusammen über 30 MB) aus GCS zu laden und zu parsen, das kostet
 * Sekunden. Nach Ablauf der Frist bekommt der Aufrufer deshalb sofort den
 * Stand von vorhin, und gerechnet wird im Hintergrund. Nur über Mitternacht
 * wird gewartet (s. `cacheGueltig`): da wären die Zahlen falsch, nicht bloß alt.
 */
export async function getGebietsDaten(): Promise<GebietsDaten> {
  const heute = heuteInBerlin();
  if (cache && cacheGueltig(cache, heute, Date.now())) return cache.daten;
  if (cache && cache.tag === heute) {
    // `after` statt eines losgelassenen Promises: auf Vercel friert die Instanz
    // sonst nach der Antwort ein, mitten im GCS-Download. Ein Fehler beim
    // Nachrechnen lässt den alten Stand stehen.
    after(() =>
      neuRechnen(heute).catch((err) =>
        reportServerError(err, {
          source: "server-manual",
          custom_context: { stelle: "gebiet-daten-nachrechnen" },
        })
      )
    );
    return cache.daten;
  }
  return neuRechnen(heute);
}

/**
 * Rechnet einmal neu; gleichzeitige Aufrufer DESSELBEN Tages teilen sich den
 * Lauf. Ein Lauf von gestern, der über Mitternacht hängt, zählt nicht, und
 * sein spätes Ergebnis überschreibt keinen neueren Stand.
 */
function neuRechnen(heute: string): Promise<GebietsDaten> {
  if (laufend?.tag === heute) return laufend.p;
  const lauf = {
    tag: heute,
    p: (async () => {
      const [vorlagen, sitzungen] = await Promise.all([
        getExplorerData(),
        getSitzungenData(),
      ]);
      const daten: GebietsDaten = {
        // Beide Indexe: eine Kommune ohne Vorlagen (Amt Probemark) faellt sonst raus.
        kommunen: kommunenAus([...vorlagen, ...sitzungen]),
        wirkung: wirkungProKommune(vorlagen, sitzungen, heute),
        erfassung: erfassungProKommune(vorlagen, sitzungen, heute),
      };
      if (!cache || cache.tag <= heute) {
        cache = { tag: heute, ablauf: Date.now() + TTL_MS, daten };
      }
      return daten;
    })().finally(() => {
      if (laufend === lauf) laufend = null;
    }),
  };
  laufend = lauf;
  return lauf.p;
}
