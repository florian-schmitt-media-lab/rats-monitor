// Slug -> Klarname des Portals ("badessen" -> "Bad Essen").
//
// Die Regel-Anzeige des Themen-Abos zeigt, in welchen Portalen gesucht wird.
// Sie hatte dafür bis 2026-08-24 keine Namen, nur die Slugs, und verschönerte
// sie mechanisch (`slugLabel`): aus "badessen" wurde "Badessen", aus
// "fuerstenau" ein "Fuerstenau" ohne Umlaut, aus "lkos" ein "Lkos". Das las
// sich wie ein Fehler und war auch einer, denn die Namen liegen längst vor:
// jede Vorlage im Index trägt neben ihrem `slug` die Portal-Stadt.
//
// Hier steht nur die reine Ableitung; das Laden und Cachen liegt in
// lib/portal-namen-server.ts (gleiche Trennung wie kommunen-zahl ↔
// kommunen-zahl-server).

import type { FacetInput } from "./filter-sort";

export type PortalNamen = Record<string, string>;

/**
 * Die Namenstabelle aus dem Bestand. `bestand === null` (Index nicht ladbar)
 * ergibt eine leere Tabelle — die Anzeige fällt dann auf den Slug zurück,
 * statt einen Namen zu erfinden.
 *
 * Trägt ein Portal mehrere Stadt-Namen (Datenfehler, Umbenennung mitten im
 * Bestand), gewinnt der häufigste: eine einzelne verunglückte Zeile soll den
 * Namen von hunderten nicht überstimmen.
 */
export function portalNamenAus(bestand: FacetInput[] | null): PortalNamen {
  if (!bestand) return {};
  const zaehler = new Map<string, Map<string, number>>();
  for (const v of bestand) {
    const slug = (v.slug || "").trim();
    const stadt = (v.stadt || "").trim();
    if (!slug || !stadt) continue;
    let je = zaehler.get(slug);
    if (!je) zaehler.set(slug, (je = new Map()));
    je.set(stadt, (je.get(stadt) ?? 0) + 1);
  }
  const namen: PortalNamen = {};
  for (const [slug, je] of zaehler) {
    let bester = "";
    let meiste = -1;
    for (const [stadt, n] of je) {
      if (n > meiste) {
        bester = stadt;
        meiste = n;
      }
    }
    namen[slug] = bester;
  }
  return namen;
}
