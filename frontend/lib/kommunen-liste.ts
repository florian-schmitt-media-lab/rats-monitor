// Die Liste der erfassten Kommunen — eine Wahrheit für Gebiets-Seite, Popover,
// Migration und Nachrück-Hinweis.
//
// Abgeleitet wird sie aus den Facetten der Records, nicht gepflegt: eine neue
// Kommune erscheint damit von selbst, sobald sie Dokumente liefert. Speisen
// muss man sie aus BEIDEN Indexen — Vorlagen UND Sitzungen. Amt Probemark stellt
// keine einzige Sitzungsvorlage ein (an der Quelle nachgesehen: je Sitzung
// genau Bekanntmachung und Niederschrift), hat aber über hundert
// Dokumente und Mandatsträger. Allein aus `explorer.json` gespeist fehlte
// es im Gebiets-Modal komplett: nicht auswählbar, nicht mitgezählt, und für
// jeden mit gesetztem Gebiet weggefiltert.
// Die Mitgliedsgemeinden kommen aus `filter-sort.baueAufschluesselung`: fest
// gepflegt für die Samtgemeinden, aus den Records abgeleitet für die
// nordfriesischen Ämter (Begründung dort). Weil hier die Records ohnehin
// durchlaufen, kostet die Ableitung keinen zweiten Durchgang durch den Index.

import { baueAufschluesselung, stadtFacet, type FacetInput } from "./filter-sort";
import type { KommuneMitMitgliedern } from "./gebiet";

/**
 * Alle Top-Facetten des Bestands, alphabetisch, je mit ihren Mitgliedsgemeinden.
 * Rein und getestet — der Netz-/Cache-Teil liegt beim Aufrufer.
 */
export function kommunenAus(records: readonly FacetInput[]): KommuneMitMitgliedern[] {
  const aufschluesselung = baueAufschluesselung(records);
  const tops = new Set<string>();
  for (const r of records) {
    const f = stadtFacet(r);
    if (f) tops.add(f);
  }
  return [...tops]
    .sort((a, b) => a.localeCompare(b, "de"))
    .map((top) => ({ top, mitglieder: aufschluesselung.membersOf(top) }));
}

/** Nur die Namen der Top-Facetten (für `gebietKommunenStand` und Nachrücker). */
export function topFacetten(kommunen: readonly KommuneMitMitgliedern[]): string[] {
  return kommunen.map((k) => k.top);
}
