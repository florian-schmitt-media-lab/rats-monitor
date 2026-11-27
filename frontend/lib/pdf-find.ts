// Reine Logik der PDF-Findbar (Suche IM geoeffneten Dokument): Trefferliste
// ueber alle Seiten, Seitenliste und Weiter/Zurueck-Navigation. Kein DOM, kein
// React — der Viewer verdrahtet das nur.

import {
  findHighlights,
  resolveOverlaps,
  type ItemHighlight,
  type TextItem,
} from "./pdf-highlight";

// Ein Treffer der Findbar: Seite + Item + Zeichenbereich [start, end) im Item.
export type Match = {
  pageIndex: number;
  itemIndex: number;
  start: number;
  end: number;
};

// Alle Treffer aller Begriffe ueber alle Seiten, in Dokumentreihenfolge
// (Seite, dann Item, dann Position).
//
// Ueberlappungen werden aufgeloest (laengster Treffer gewinnt): `/terms`
// liefert zu einer Mehrwort-Eingabe die ganze Phrase UND die Einzelwoerter,
// die dieselbe Textstelle markieren — ohne Aufloesung zaehlte die Findbar
// denselben Treffer mehrfach und der Zaehler „3/7" waere falsch. Aufgeloest
// wird je Item (dort leben die Koordinaten), damit ueber Seiten- und
// Item-Grenzen hinweg nichts faelschlich als Ueberlappung gilt.
export function collectMatches(
  pagesText: TextItem[][],
  terms: string[]
): Match[] {
  const out: Match[] = [];
  pagesText.forEach((items, pageIndex) => {
    // findHighlights sortiert bereits nach Item und Startposition.
    const perItem = new Map<number, ItemHighlight[]>();
    for (const h of findHighlights(items, terms)) {
      const list = perItem.get(h.itemIndex);
      if (list) list.push(h);
      else perItem.set(h.itemIndex, [h]);
    }
    for (const itemIndex of [...perItem.keys()].sort((a, b) => a - b)) {
      const kept = resolveOverlaps(perItem.get(itemIndex) ?? []).sort(
        (a, b) => a.start - b.start
      );
      for (const h of kept) {
        out.push({ pageIndex, itemIndex, start: h.start, end: h.end });
      }
    }
  });
  return out;
}

// Seiten mit mindestens einem Treffer, 1-basiert (Anzeige „Seiten: 2 · 5 · 11"),
// dedupliziert und aufsteigend — unabhaengig von der Reihenfolge der Treffer.
export function pagesWithMatches(matches: Match[]): number[] {
  const seiten = new Set(matches.map((m) => m.pageIndex + 1));
  return [...seiten].sort((a, b) => a - b);
}

// Naechster/vorheriger Treffer-Index mit Umlauf (‹ › in der Findbar).
export function stepMatch(current: number, total: number, dir: 1 | -1): number {
  if (total <= 0) return 0; // kein Treffer -> kein aktiver Index (nie NaN)
  return (current + dir + total) % total;
}

// Aus den Such-Varianten (`/terms`) die auswaehlen, die auf mindestens einer
// Seite wirklich etwas treffen. Unsinns-Varianten fallen so von selbst raus,
// statt die Trefferliste aufzublaehen. Reihenfolge der uebrigen bleibt stabil;
// trifft KEINE Variante, kommt eine leere Liste zurueck — was der Aufrufer
// daraus macht (Original-Term markieren, „Keine Treffer" zeigen), entscheidet er.
export function selectEffectiveTerms(
  pagesText: TextItem[][],
  terms: string[]
): string[] {
  return terms.filter((t) =>
    pagesText.some((items) => findHighlights(items, [t]).length > 0)
  );
}

// Mehrwort-Eingabe in Einzelwoerter zerlegen. Die Findbar markiert jedes Wort
// einzeln (konsistent zur Hauptsuche, die mit AND arbeitet).
export function splitQuery(input: string): string[] {
  return input.trim().split(/\s+/).filter(Boolean);
}
