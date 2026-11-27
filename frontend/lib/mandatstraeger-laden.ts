// Browser-Lader für das Teil der Mandatsträger-Seite (`/api/mandatstraeger/
// [gebiet]`), Muster lib/explorer-aktuell-laden.ts in klein: ein Abruf je
// Gebiet, Modul-Cache, damit ein Zurück aus dem Dossier sofort da ist, und ein
// abgelaufener Stand wird sofort geliefert und im Hintergrund erneuert.

import { reportError } from "@/lib/error-reporting/reporter";
import type { MandatstraegerTeil } from "./mandatstraeger";
import type { GebietKey } from "./regionen";

const TTL_MS = 5 * 60 * 1000;

type Stand = { teil: MandatstraegerTeil | null; geholt: number; laufend: Promise<MandatstraegerTeil> | null };
const staende = new Map<GebietKey, Stand>();

function standVon(gebiet: GebietKey): Stand {
  let s = staende.get(gebiet);
  if (!s) staende.set(gebiet, (s = { teil: null, geholt: 0, laufend: null }));
  return s;
}

function lade(gebiet: GebietKey): Promise<MandatstraegerTeil> {
  const s = standVon(gebiet);
  if (s.laufend) return s.laufend;
  const lauf = fetch(`/api/mandatstraeger/${gebiet}`)
    .then(async (r) => {
      if (!r.ok) throw new Error(`mandatstraeger/${gebiet} HTTP ${r.status}`);
      const teil = (await r.json()) as MandatstraegerTeil;
      if (teil?.v !== 1 || teil.gebiet !== gebiet || !Array.isArray(teil.zeilen)) {
        throw new Error(`mandatstraeger/${gebiet}: unbrauchbare Antwort`);
      }
      s.teil = teil;
      s.geholt = Date.now();
      return teil;
    })
    .finally(() => {
      s.laufend = null;
    });
  s.laufend = lauf;
  return lauf;
}

export function holeTeil(gebiet: GebietKey): Promise<MandatstraegerTeil> {
  const s = standVon(gebiet);
  if (s.teil) {
    if (Date.now() - s.geholt > TTL_MS && !s.laufend) {
      lade(gebiet).catch((err) => reportError(err, { bereich: "mandatstraeger-hintergrund" }));
    }
    return Promise.resolve(s.teil);
  }
  return lade(gebiet);
}

/** Synchroner Blick in den Cache (Mount nach einem Zurück, ohne Platzhalter). */
export function teilSofort(gebiet: GebietKey): MandatstraegerTeil | null {
  return staende.get(gebiet)?.teil ?? null;
}
