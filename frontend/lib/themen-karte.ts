// Reine Anzeige-Logik der Themen-Karte auf „Meine Themen" (Variante D in
// `mockups/meine-themen-bearbeiten-varianten.html`). Die Karte selbst
// (`app/themen-monitoring/themen-karte.tsx`) rendert nur, was hier steht.

import { sekundenText, type AboTreffer, type Laufend, type Rueckblick } from "./abo";
import { formatDatum } from "./format-date";

/**
 * Was unter der Meta-Zeile einer Karte steht.
 *
 * `null` heißt „nie gerechnet", eine leere Trefferliste heißt „gerechnet,
 * nichts gefunden": fachlich das Gegenteil voneinander, obwohl beides keine
 * Treffer zeigt. Nur mit Treffern gibt es etwas aufzuklappen.
 */
export type Trefferzeile =
  | { art: "ohne" }
  | { art: "leer"; text: string }
  | { art: "treffer"; text: string };

export function trefferzeile(rueckblick: Rueckblick | null | undefined): Trefferzeile {
  if (!rueckblick) return { art: "ohne" };
  const n = rueckblick.treffer.length;
  const tage = rueckblick.tage || 90;
  if (n === 0) return { art: "leer", text: `Keine Treffer in ${tage} Tagen` };
  return { art: "treffer", text: `${n} Treffer in ${tage} Tagen` };
}

/**
 * Die Zeile über der aufgeklappten Liste. „neueste zuerst" gilt nur, weil die
 * Karte die Treffer mit `sortiereNeuesteZuerst` ordnet: der Dienst liefert
 * sie nach Relevanz, und der Zustell-Lauf hängt neue Treffer hinten an.
 */
export function rueckblickStandText(rueckblick: Rueckblick): string {
  const tage = rueckblick.tage || 90;
  const datum = formatDatum(rueckblick.stand);
  const vom = /^\d{2}\.\d{2}\.\d{4}$/.test(datum) ? ` vom ${datum}` : "";
  return `Rückblick${vom} über ${tage} Tage, neueste zuerst`;
}

/**
 * Die Treffer, neueste oben. Stabil: gleiche Tage behalten die Relevanz-
 * Reihenfolge des Dienstes, Undatiertes steht am Ende statt geraten.
 */
export function sortiereNeuesteZuerst(treffer: AboTreffer[]): AboTreffer[] {
  const tag = (t: AboTreffer) => (/^\d{4}-\d{2}-\d{2}/.test(t.datum ?? "") ? t.datum.slice(0, 10) : "");
  return [...treffer].sort((a, b) => {
    const x = tag(a);
    const y = tag(b);
    if (x === y) return 0;
    if (!x) return 1;
    if (!y) return -1;
    return x < y ? 1 : -1;
  });
}

/** Der Menüpunkt zum Rückblick: zum ersten Mal rechnen oder nachrechnen. */
export function rueckblickAktionText(hatRueckblick: boolean): string {
  return hatRueckblick ? "Rückblick neu berechnen" : "90-Tage-Rückblick berechnen";
}

/**
 * Der Laufhinweis in der Trefferzeile, nur in der Karte, deren Rückblick
 * gerade rechnet. Er steht auch zugeklappt da; Beispielmail und Teilen
 * meldet weiter die Ladeanzeige der Seite.
 */
export function kartenLaufText(laufend: Laufend, aboId: string, sekunden: number): string | null {
  if (!laufend || laufend.aktion !== "rueckblick" || laufend.id !== aboId) return null;
  return `Rückblick läuft, ${sekundenText(sekunden)}`;
}

/** Die Rückfrage vor dem Löschen, mit Titel und Folge. */
export function loeschfrageText(titel: string): string {
  return `„${titel}“ löschen? Es kommen danach keine Mails mehr dazu.`;
}
