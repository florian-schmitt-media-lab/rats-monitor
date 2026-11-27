// Explorer-Ereignisse fürs Zählwerk, deren Detail mehr als ein Wort ist.
//
// 1. Welcher Filter benutzt wurde, als Enum im Detail von `filter_used`.
//
// Bis 2026-09-29 trug das Ereignis kein Detail: man sah, DASS gefiltert wurde,
// aber nicht, ob nach Kommune, Gremium oder Zeitraum. Das Detail ist bewusst
// nur die ART des Filters, nie sein Wert: eine gewählte Dienststelle oder ein
// Gremiumsname wäre Rechercheinhalt und gehört nicht ins Zählwerk
// (registry.ts, Regel zu `detail`).
//
// Eigene Datei statt Inline-Objekt an der Call-Site: explorer-client.tsx ist
// die meistberührte Datei des Frontends, eine importierte Funktion ist dort
// EINE Zeile Diff (Muster call-sites.ts).

import { trackFeature } from "./tracker";

export const FILTER_ARTEN = [
  "kommune",
  "gemeinde",
  "zeitraum",
  "vorlagenart",
  "beschluss",
  "abstimmung",
  "doktyp",
  "gremium",
  "dienststelle",
  "sortierung",
] as const;

export type FilterArt = (typeof FILTER_ARTEN)[number];

/** Filter gesetzt/umgeschaltet oder eine Rubrik zurückgesetzt. */
export type FilterAktion = "setzen" | "zuruecksetzen";

export function filterDetail(
  filter: FilterArt,
  aktion: FilterAktion = "setzen",
): { filter: FilterArt; aktion: FilterAktion } {
  return { filter, aktion };
}

// Die Rubrik-Schlüssel der Filterleiste (FilterAufklapper) sind historisch
// kurz („dst", „sdok"); im Zählwerk stehen sprechende Wörter.
const RUBRIKEN: Record<string, FilterArt> = {
  stadt: "kommune",
  zeit: "zeitraum",
  art: "vorlagenart",
  status: "beschluss",
  sdok: "doktyp",
  gremium: "gremium",
  dst: "dienststelle",
};

export function filterAusRubrik(rubrik: string): FilterArt | null {
  return RUBRIKEN[rubrik] ?? null;
}

/** Meldet einen benutzten Filter. */
export function meldeFilter(filter: FilterArt | null, aktion: FilterAktion = "setzen"): void {
  // Ohne bekannte Art zählt der Filter trotzdem, nur ohne Angabe welcher.
  trackFeature("filter_used", filter ? filterDetail(filter, aktion) : { aktion });
}

// 2. Ein Suchvorschlag über der Trefferliste wurde angeklickt: „Vorlage
//    öffnen" (die Eingabe war eine Vorlagennummer), „Gremium öffnen" oder
//    „Nächste Sitzung". Beantwortet, ob die Navigationssuche den Umweg über die
//    Trefferliste wirklich erspart. `ziel` ist ein Enum, `kommune` der Slug;
//    der Suchbegriff selbst steht im Protokoll, nie hier.

export type SuchVorschlagZiel = "vorlage" | "gremium" | "sitzung";

export function suchVorschlagDetail(
  ziel: SuchVorschlagZiel,
  kommune: string | null | undefined,
): Record<string, string> {
  return kommune ? { ziel, kommune } : { ziel };
}

export function meldeSuchVorschlag(ziel: SuchVorschlagZiel, kommune?: string | null): void {
  trackFeature("such_vorschlag", suchVorschlagDetail(ziel, kommune));
}
