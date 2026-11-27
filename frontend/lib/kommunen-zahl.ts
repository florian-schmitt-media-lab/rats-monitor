// Die EINE Kommunen-Zahl der App.
//
// Sie stand bis 2026-08-13 an drei Stellen in drei verschiedenen Fassungen:
// „alle 14 Kommunen" auf Heute (das waren Städte und Samtgemeinden, also die
// Auswahl-Ebene des Gebiets), „20 Kommunen" im Explorer-Kopf (die echten
// Einzelkommunen) und zweimal ein hartkodiertes „18" (Anmeldeseite und Meine
// Themen — der Stand der Portale von damals). Wer die App an einem Tag von
// links nach rechts las, bekam drei Antworten auf dieselbe Frage.
//
// Maßgeblich ist die Semantik von `countKommunen` (lib/filter-sort.ts):
// Mitgliedsgemeinde, sonst Portal-Stadt. Sie zählt, was ein Leser „Kommune"
// nennt — die Gemeinde Alfhausen ist eine, auch wenn ihre Vorlagen über das
// Portal der Samtgemeinde Bersenbrück kommen.
//
// Seit 2026-09-23 gibt es genau zwei Kommunen-Zahlen, und beide kommen von
// hier: GESAMT (alle erfassten Gebiete, Anmeldeseite und „Meine Themen") und
// JE GEBIET (Explorer, seit 2026-09-29 nicht mehr auf Heute). Die
// Gebietszahlen sind Teile der Gesamtzahl, keine eigene Zählung. Eine Ansicht, die die Gebietszahl zeigt, nennt das
// Gebiet dazu; sonst liest „20" neben „60" wie ein Widerspruch. Der Anker-Test
// (kommunen-zahl-anker.test.ts) hält fest, dass niemand außerhalb dieser Datei
// selbst zählt oder eine Zahl festschreibt.
//
// Hier steht nur die reine Entscheidung; das Laden und Cachen liegt in
// lib/kommunen-zahl-server.ts (gleiche Trennung wie gebiet-daten ↔
// gebiet-daten-server).

import { countKommunen, type FacetInput } from "./filter-sort";

/**
 * Wie viele Kommunen ein Datensatz umfasst: Mitgliedsgemeinde, sonst
 * Portal-Stadt. Der einzige Weg zur Zählung für Ansichten, die ihren
 * Datensatz selbst halten (der Explorer zählt, was er gerade zeigt).
 */
export function zaehleKommunen(records: FacetInput[]): number {
  return countKommunen(records);
}

/**
 * Wie viele Portale (RIS-Slugs) der Bestand umfasst. Eine andere Einheit als
 * Kommunen: hinter einem Samtgemeinde-Portal stehen mehrere Kommunen. Die
 * Nutzungs-Statistik misst angesehene Portale und braucht diesen Nenner.
 */
export function zaehlePortale(bestand: FacetInput[]): number {
  return new Set(bestand.map((r) => r.slug).filter(Boolean)).size;
}

/**
 * Die anzuzeigende Kommunen-Zahl.
 *
 * `bestand === null` heißt „konnte nicht geladen werden". `null` als Ergebnis
 * heißt „es gibt gerade keine belastbare Zahl" — die aufrufende Seite
 * formuliert dann ohne Zahl, statt eine erfundene zu zeigen.
 */
export function kommunenZahlAus(
  bestand: FacetInput[] | null,
  letzterStand: number | null
): number | null {
  if (bestand === null) return letzterStand;
  const wert = countKommunen(bestand);
  return wert > 0 ? wert : letzterStand;
}
