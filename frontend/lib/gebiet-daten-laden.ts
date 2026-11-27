// Der Browser-Teil der Gebiets-Aggregate: EIN Abruf von `/api/gebiet-daten`
// je Sitzung, geteilt zwischen Vorladen und Öffnen des Modals.
//
// WARUM vorladen: Die Route rechnet auf einer kalten Instanz erst beide Indexe
// (zusammen über 30 MB) durch, das dauert Sekunden. Wartete das Modal erst beim
// Klick darauf, sähe man genau diese Sekunden als „Wird geladen …". Die App-Schale
// stößt den Abruf deshalb im Leerlauf nach dem Seitenaufbau an; öffnet jemand das
// Modal, bevor er fertig ist, hängt es sich an denselben laufenden Abruf.

import { parseGebietsDaten, type GebietsDaten } from "@/lib/gebiet-daten";

let gemerkt: GebietsDaten | null = null;
let laufend: Promise<GebietsDaten> | null = null;

/** Der schon geladene Stand, oder `null`, solange noch keiner da ist. */
export function gemerkteGebietsDaten(): GebietsDaten | null {
  return gemerkt;
}

/**
 * Lädt die Aggregate, höchstens einmal gleichzeitig und danach aus dem Speicher.
 * Ein gescheiterter Abruf wird nicht gemerkt: der nächste Aufruf versucht neu.
 */
export function ladeGebietsDaten(): Promise<GebietsDaten> {
  if (gemerkt) return Promise.resolve(gemerkt);
  laufend ??= (async () => {
    const res = await fetch("/api/gebiet-daten");
    if (!res.ok) throw new Error(`gebiet-daten GET ${res.status}`);
    const geprueft = parseGebietsDaten(await res.json());
    if (!geprueft) throw new Error("gebiet-daten: unbrauchbare Antwort");
    gemerkt = geprueft;
    return geprueft;
  })().finally(() => {
    laufend = null;
  });
  return laufend;
}
