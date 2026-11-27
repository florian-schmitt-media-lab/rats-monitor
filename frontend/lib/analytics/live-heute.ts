// Live-Nachschlag für den HEUTIGEN Tag auf `/statistik` (SPEC §12.2).
//
// **Warum diese Funktion schmal ist und bleiben muss.** Die vollständige
// Aggregation der Roh-Events lebt in Python (`analytics_rollup.py`) und läuft
// nachts. Eine zweite, vollständige Fassung in TypeScript wäre ein
// Zwillings-Risiko ohne Not: zwei Implementierungen derselben Kennzahlen
// driften unweigerlich auseinander, und dann steht auf derselben Seite für
// denselben Zeitraum zweimal eine andere Zahl. Deshalb speist dieses Modul
// ausschließlich die drei Kern-Karten des laufenden Tages (aktive Nutzer,
// Events, Zeit). Alles Weitere (Archiv-Tiefe, Top-Dokumente, Funnel, Features)
// kommt aus dem Rollup und erscheint für heute schlicht noch nicht. Die Karten
// des laufenden Tages sind eine Vorschau, die Wahrheit ist der nächtliche
// Rollup, und genau das steht so auf der Seite.
//
// Reine Funktion: kein Netz, kein GCS. Gelesen wird der Tag von
// `journal-store.ladeJournalTag`.

import type { JournalTag } from "./journal-store";
import type { JournalObjekt, NutzungsEvent } from "./types";

/** Objekt-Deckel für den Live-Nachschlag (SPEC §12.2). */
export const LIVE_DECKEL = 2000;

/** Deckel je Einzelsegment, identisch zum Rollup (SPEC §8.2): 60 Minuten. */
export const SEGMENT_DECKEL_MS = 60 * 60 * 1000;

export type LiveHeute = {
  /** Anzahl distinct Pseudonyme mit mindestens einem Event. */
  nutzer: number;
  events: number;
  zeitMs: number;
  /** Wie viele Journal-Objekte tatsächlich eingerechnet wurden (nach Dedupe). */
  objekte: number;
  /** Wie viele Objekte der Tag insgesamt hat. */
  gefunden: number;
  vollstaendig: boolean;
  /** Klartext-Hinweis, wenn der Deckel gegriffen hat; sonst null. */
  hinweis: string | null;
  /** Wie viele Segmente auf SEGMENT_DECKEL_MS gekappt wurden. */
  gekappteSegmente: number;
  /** Wie viele Objekte als Eigen-Traffic übergangen wurden (SPEC §5.5) —
   *  beim Lesen und hier zusammen. */
  ausgeschlossen: number;
};

/**
 * Dauer eines Segments, oder `null`, wenn der Wert nichts taugt.
 *
 * Kaputte Werte werden ÜBERSPRUNGEN und nicht auf 0 gekappt: eine 0 sähe im
 * Aggregat wie ein gemessenes, sehr kurzes Segment aus. Was nicht messbar war,
 * soll auch nicht als Messung erscheinen.
 */
function segmentDauer(roh: unknown): number | null {
  if (typeof roh !== "number" || !Number.isFinite(roh) || roh < 0) return null;
  return roh;
}

/** Ein Objekt ist nur brauchbar, wenn es eine Event-Liste mitbringt. Ein
 *  halb geschriebenes oder von Hand verstümmeltes Objekt darf die ganze
 *  Statistik-Seite nicht in einen Fehler kippen. */
function istBrauchbar(objekt: unknown): objekt is JournalObjekt {
  return (
    Boolean(objekt) &&
    typeof objekt === "object" &&
    Array.isArray((objekt as { events?: unknown }).events)
  );
}

/**
 * Die drei Kern-Kennzahlen des laufenden Tages aus den Roh-Objekten.
 *
 * Deduplizierung über `batch`: ein doppelt geliefertes Beacon überschreibt im
 * Normalfall sein eigenes Objekt (die Batch-Id steht im Objektnamen), fällt das
 * Duplikat aber über eine Sekunden- oder Tagesgrenze, liegen zwei Objekte im
 * Bucket. Ohne diesen zweiten Riegel zählte ein solches Beacon doppelt. Objekte
 * ganz ohne Batch-Id zählen einzeln, statt weggeworfen zu werden: eine fehlende
 * Id ist ein Erfassungsmangel, kein Grund, ein Ereignis zu unterschlagen.
 */
export function aggregiereHeute(
  tag: JournalTag,
  ausgeschlossenePseudonyme?: ReadonlySet<string>,
): LiveHeute {
  const objekte: JournalObjekt[] = Array.isArray(tag?.objekte) ? tag.objekte : [];
  const gefunden = typeof tag?.gefunden === "number" ? tag.gefunden : 0;
  const vollstaendig = tag?.vollstaendig !== false;

  const gesehen = new Set<string>();
  const nutzer = new Set<string>();
  let events = 0;
  let zeitMs = 0;
  let gezaehlteObjekte = 0;
  let gekappteSegmente = 0;
  // Was der Ladeweg schon aussortiert hat, zählt mit: der Deckel liest den
  // Eigen-Traffic zwar, gibt ihn aber nicht weiter (`journal-store.LESE_BUDGET`).
  // Beide Wege sind derselbe Sachverhalt und ergeben EINE Zahl auf der Karte.
  let ausgeschlossen = typeof tag?.ausgeschlossen === "number" ? tag.ausgeschlossen : 0;

  for (const objekt of objekte) {
    if (!istBrauchbar(objekt)) continue;
    // Eigen-Traffic raus, VOR dem Dedupe und vor jeder Zählung. Der Rollup tut
    // dasselbe für die abgeschlossenen Tage; ohne diesen Riegel stünde der Betreiber
    // ausgerechnet in der Karte des laufenden Tages, weil Suchdienst und
    // Mail-Klick ohne Session schreiben und die Adress-Liste dort nicht greift.
    if (
      ausgeschlossenePseudonyme &&
      typeof objekt.nutzer === "string" &&
      ausgeschlossenePseudonyme.has(objekt.nutzer)
    ) {
      ausgeschlossen += 1;
      continue;
    }
    const batch = typeof objekt.batch === "string" ? objekt.batch : "";
    if (batch) {
      if (gesehen.has(batch)) continue;
      gesehen.add(batch);
    }
    gezaehlteObjekte += 1;

    // Ein Pseudonym zählt erst mit einem Event: ein leerer Batch belegt keine
    // Aktivität. `null` ist der angemeldete-freie Weg (Suchdienst, Mail-Klick)
    // — seine Events zählen, ein Nutzer wird daraus nicht.
    let hatEvent = false;
    for (const event of objekt.events as NutzungsEvent[]) {
      if (!event || typeof event !== "object") continue;
      events += 1;
      hatEvent = true;
      if (event.art !== "dauer") continue;
      const dauer = segmentDauer(event.dauerMs);
      if (dauer === null) continue;
      if (dauer > SEGMENT_DECKEL_MS) {
        gekappteSegmente += 1;
        zeitMs += SEGMENT_DECKEL_MS;
      } else {
        zeitMs += dauer;
      }
    }
    if (hatEvent && typeof objekt.nutzer === "string" && objekt.nutzer) {
      nutzer.add(objekt.nutzer);
    }
  }

  return {
    nutzer: nutzer.size,
    events,
    zeitMs,
    objekte: gezaehlteObjekte,
    gefunden,
    vollstaendig,
    // Bewusst ohne Gedankenstrich (Projektregel für alles, was ein Mensch
    // liest). Genannt wird die tatsächlich eingerechnete Objektzahl, nicht der
    // Deckel: nach dem Dedupe sind das zwei verschiedene Zahlen, und die
    // Anzeige soll sagen, worauf die Karten wirklich beruhen.
    // Bezugsgrösse sind die ZÄHLBAREN Objekte, nicht alle gefundenen: sonst
    // stünde „1.400 von 2.500" neben „800 Eigen-Traffic nicht eingerechnet",
    // und die beiden Zahlen gingen nicht auf.
    hinweis: vollstaendig
      ? null
      : `heute unvollständig, ${gezaehlteObjekte.toLocaleString("de-DE")} von ${Math.max(gezaehlteObjekte, gefunden - ausgeschlossen).toLocaleString("de-DE")} Objekten`,
    gekappteSegmente,
    ausgeschlossen,
  };
}
