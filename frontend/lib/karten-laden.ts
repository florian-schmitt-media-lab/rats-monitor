// Der Browser-Teil der Gebietskarten: je Datei EIN Abruf je Sitzung, geteilt
// zwischen Vorladen und Anzeigen. Geladen wird nur das aktive Gebiet und die
// Übersicht; alle Gebietsdateien zusammen wären gut 1 MB.
//
// Die Dateien liegen statisch unter `public/karten/` (Quelle und Neubau:
// `scripts/karten/README.md`) und tragen keine Nutzerdaten.

import {
  parseKarte,
  parseUebersicht,
  type KartenGebiet,
  type KartenUebersicht,
} from "@/lib/karten";
import type { GebietKey } from "@/lib/regionen";

const gemerkt = new Map<string, unknown>();
const laufend = new Map<string, Promise<unknown>>();

function lade<T>(pfad: string, pruefe: (roh: unknown) => T | null): Promise<T> {
  if (gemerkt.has(pfad)) return Promise.resolve(gemerkt.get(pfad) as T);
  let p = laufend.get(pfad) as Promise<T> | undefined;
  if (!p) {
    p = (async () => {
      const res = await fetch(pfad);
      if (!res.ok) throw new Error(`karte GET ${pfad} ${res.status}`);
      const geprueft = pruefe(await res.json());
      if (!geprueft) throw new Error(`karte ${pfad}: unbrauchbare Datei`);
      gemerkt.set(pfad, geprueft);
      return geprueft;
    })().finally(() => laufend.delete(pfad));
    laufend.set(pfad, p);
  }
  return p;
}

const pfadGebiet = (g: GebietKey) => `/karten/${g}.json`;
const PFAD_UEBERSICHT = "/karten/uebersicht.json";

export function ladeKarte(gebiet: GebietKey): Promise<KartenGebiet> {
  return lade(pfadGebiet(gebiet), parseKarte);
}
export function gemerkteKarte(gebiet: GebietKey): KartenGebiet | null {
  return (gemerkt.get(pfadGebiet(gebiet)) as KartenGebiet | undefined) ?? null;
}
export function ladeUebersicht(): Promise<KartenUebersicht> {
  return lade(PFAD_UEBERSICHT, parseUebersicht);
}
export function gemerkteUebersicht(): KartenUebersicht | null {
  return (gemerkt.get(PFAD_UEBERSICHT) as KartenUebersicht | undefined) ?? null;
}
