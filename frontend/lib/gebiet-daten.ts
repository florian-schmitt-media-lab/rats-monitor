// Die Aggregate der Gebiets-Auswahl als eigenes Datenpaket — reine, auf beiden
// Seiten nutzbare Teile.
//
// WARUM diese Datei getrennt von `gebiet-daten-server.ts` liegt: die Zahlen
// entstehen aus zwei rund 6 MB großen Indexen und werden deshalb ausschließlich
// serverseitig gerechnet. Das Vollbild-Modal läuft aber im Browser und holt sie
// über `/api/gebiet-daten`. Es braucht die Typen und die Antwort-Prüfung, darf
// aber den Server-Teil nicht importieren, sonst zöge der die Index-Abrufe mit
// ins Client-Bundle.

import type { ErfassungsStand } from "./erfassungszeitraum";
import type { KommuneMitMitgliedern } from "./gebiet";
import type { KommunenWirkung, WirkungsIndex } from "./gebiet-wirkung";

/** Alles, was die Gebiets-Auswahl an Server-Daten braucht. */
export type GebietsDaten = {
  kommunen: KommuneMitMitgliedern[];
  wirkung: WirkungsIndex;
  /**
   * Startmonat je Kommune (`"JJJJ-MM"`), Grundlage von „Erfasst seit".
   *
   * Optional gelesen: eine Antwort aus dem Cache einer älteren Auslieferung
   * trägt das Feld nicht, und dann soll die Auswahl ohne Zeitraum-Zeile
   * erscheinen statt gar nicht (s. `parseGebietsDaten`).
   */
  erfassung: ErfassungsStand;
};

/** Ein Eintrag des serverseitigen TTL-Caches (s. `gebiet-daten-server.ts`). */
export type CacheEintrag = {
  /** Der Berliner Kalendertag, für den gerechnet wurde. */
  tag: string;
  /** Zeitpunkt (ms), ab dem der Eintrag nicht mehr gilt. */
  ablauf: number;
};

/**
 * Gilt der zwischengespeicherte Stand noch?
 *
 * Zwei Bedingungen, und die zweite ist die, die man vergisst: Über Mitternacht
 * verschiebt sich das 12-Monats-Fenster der Aggregate. Ein Eintrag von gestern
 * zählte Dokumente mit, die heute aus dem Fenster gefallen sind. Deshalb gehört
 * der Tag in den Cache-Schlüssel, nicht nur die Frist.
 */
export function cacheGueltig(
  eintrag: CacheEintrag | null,
  tag: string,
  jetzt: number
): boolean {
  if (!eintrag) return false;
  if (eintrag.tag !== tag) return false;
  return jetzt < eintrag.ablauf;
}

function istObjekt(wert: unknown): wert is Record<string, unknown> {
  return typeof wert === "object" && wert !== null && !Array.isArray(wert);
}

function alsWirkung(wert: unknown): KommunenWirkung | null {
  if (!istObjekt(wert)) return null;
  const { dokumente, letzte30, sitzungsdokumente, gremien } = wert;
  if (
    typeof dokumente !== "number" ||
    typeof letzte30 !== "number" ||
    typeof gremien !== "number"
  ) {
    return null;
  }
  return {
    dokumente,
    letzte30,
    gremien,
    // TOLERANT, aus demselben Grund wie beim `erfassung`-Feld: eine Antwort aus
    // dem Cache einer älteren Auslieferung trägt das Feld nicht. Ein `null` an
    // dieser Stelle würfe die GESAMTE Wirkungs-Tabelle weg und stellte die
    // Spalte „Was das bewirkt" auf 0; mit dem Rückfall entfällt still nur die
    // Zusatzzeile zu den Sitzungsdokumenten.
    sitzungsdokumente: typeof sitzungsdokumente === "number" ? sitzungsdokumente : 0,
  };
}

/**
 * Prüft die Antwort von `/api/gebiet-daten`.
 *
 * Bewusst tolerant im Kleinen und streng im Großen: fehlt die Grundform
 * (`kommunen`-Liste, `wirkung`-Objekt), gibt es `null` und der Aufrufer meldet
 * einen Fehler. Einzelne unbrauchbare Einträge fliegen dagegen still raus —
 * eine Kommune ohne Namen wäre in der Auswahl eine leere, nicht anklickbare
 * Kachel, und eine Wirkungszahl, die keine Zahl ist, machte aus der Summe
 * rechts ein `NaN`.
 */
export function parseGebietsDaten(roh: unknown): GebietsDaten | null {
  if (!istObjekt(roh)) return null;
  if (!Array.isArray(roh.kommunen)) return null;
  if (!istObjekt(roh.wirkung)) return null;

  const kommunen: KommuneMitMitgliedern[] = [];
  for (const eintrag of roh.kommunen) {
    if (!istObjekt(eintrag)) continue;
    if (typeof eintrag.top !== "string" || eintrag.top === "") continue;
    const mitglieder = Array.isArray(eintrag.mitglieder)
      ? eintrag.mitglieder.filter((m): m is string => typeof m === "string")
      : [];
    kommunen.push({ top: eintrag.top, mitglieder });
  }

  const wirkung: WirkungsIndex = {};
  for (const [key, wert] of Object.entries(roh.wirkung)) {
    const w = alsWirkung(wert);
    if (w) wirkung[key] = w;
  }

  const erfassung: ErfassungsStand = {};
  if (istObjekt(roh.erfassung)) {
    for (const [key, wert] of Object.entries(roh.erfassung)) {
      if (typeof wert === "string" && /^\d{4}-\d{2}$/.test(wert)) erfassung[key] = wert;
    }
  }

  return { kommunen, wirkung, erfassung };
}
