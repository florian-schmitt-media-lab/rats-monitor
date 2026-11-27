// Serialisierung des Explorer-Filterzustands in einen URL-Query-String und
// zurück — damit ein gefilterter Stand teilbar ist (Adressleiste spiegelt die
// Auswahl). Bewusst OHNE React/DOM-Bezug, damit die Logik isoliert mit Vitest
// testbar ist; das Lesen/Schreiben der echten URL (History API) liegt in
// app/explorer-client.tsx. Schwester-Modul zu filter-sort.ts.

import { SORT_DEFAULT, istSortValue, type SortValue } from "./sortierung";

// Die gültigen Listen-Sortierungen liegen als EINE Registry in lib/sortierung.ts
// (Werte, Labels, Vergleicher). Früher standen sie hier, im explorer-client als
// handgepflegte Kopie `type Sort`, in den <option>-Labels und noch einmal als
// SORT_LABELS in feedback-context.ts — vier Fassungen, die schon auseinander-
// gelaufen waren. Hier bleibt nur die URL-Serialisierung. Der Default wird in
// der URL weggelassen.
export type { SortValue };

// Der teilbare Filterzustand des Explorers (ohne reine Anzeige-Prefs wie die
// Dropdown-Sortierung und ohne transiente UI wie das Gremium-Popover).
export type FilterState = {
  q: string;
  staedte: string[];
  // Optionale Einzelgemeinde-Verfeinerung innerhalb einer gewählten Samtgemeinde
  // (Bersenbrück/Samtgemeinde Lindental). Leer = ganze Samtgemeinde. Siehe memberFacet in
  // filter-sort.ts.
  gemeinden: string[];
  arten: string[];
  // Gewählte Sitzungsdokument-Doktypen (protokoll, beschlussuebersicht,
  // tagesordnung, einladung, sonstige). Leer = Facette inaktiv.
  sdok: string[];
  // Beschluss-Status: Ergebnis-Facette (angenommen, abgelehnt, empfohlen …)
  // und getrennt davon das Abstimmungsverhältnis. Zwei Facetten statt einer
  // flachen Werteliste — „einstimmig angenommen" ist die Kombination beider.
  // Leer = Facette inaktiv. Siehe lib/beschluss-status.ts.
  status: string[];
  mehrheit: string[];
  dst: string;
  gremiumId: string;
  mfrom: string;
  mto: string;
  sort: SortValue;
  // Nur Vorlagen mit mindestens einem per OCR (Document AI) durchsuchbar
  // gemachten Dokument. Default aus -> in der URL weggelassen.
  ocr: boolean;
};

export const DEFAULT_FILTERS: FilterState = {
  q: "",
  staedte: [],
  gemeinden: [],
  arten: [],
  sdok: [],
  status: [],
  mehrheit: [],
  dst: "",
  gremiumId: "",
  mfrom: "",
  mto: "",
  sort: SORT_DEFAULT,
  ocr: false,
};

// Kurze, gut lesbare Query-Parameter-Namen.
const P = {
  q: "q",
  stadt: "stadt",
  gemeinde: "gemeinde",
  art: "art",
  sdok: "sdok",
  status: "status",
  // "abst" statt "mehrheit": kurz, und es kollidiert nicht mit dem Feld
  // beratungen[].status der Beratungsfolge, das eine ABSICHT beschreibt
  // ("Vorberatung", "Entscheidung") und kein Ergebnis.
  mehrheit: "abst",
  dst: "dst",
  gremium: "gremium",
  von: "von",
  bis: "bis",
  sort: "sort",
  ocr: "ocr",
} as const;

/**
 * Alle Query-Parameter, die einen Explorer-Filterzustand tragen — in der
 * Reihenfolge von P. Gebraucht von lib/explorer-link.ts, um einen geteilten
 * Alt-Link auf „/" als Explorer-Link zu erkennen. Bewusst hier abgeleitet und
 * nicht dort noch einmal aufgezählt: eine zweite Liste liefe beim nächsten
 * neuen Filter still auseinander.
 */
export const FILTER_PARAMS: readonly string[] = Object.values(P);

// Filterzustand → Query-String (ohne führendes "?"). Leere Filter und die
// Standard-Sortierung werden weggelassen → möglichst kurze, saubere URLs.
export function encodeFilters(state: FilterState): string {
  const params = new URLSearchParams();
  const q = state.q.trim();
  if (q) params.set(P.q, q);
  if (state.staedte.length) params.set(P.stadt, state.staedte.join(","));
  if (state.gemeinden.length) params.set(P.gemeinde, state.gemeinden.join(","));
  if (state.arten.length) params.set(P.art, state.arten.join(","));
  if (state.sdok.length) params.set(P.sdok, state.sdok.join(","));
  if (state.status.length) params.set(P.status, state.status.join(","));
  if (state.mehrheit.length) params.set(P.mehrheit, state.mehrheit.join(","));
  if (state.dst) params.set(P.dst, state.dst);
  if (state.gremiumId) params.set(P.gremium, state.gremiumId);
  if (state.mfrom) params.set(P.von, state.mfrom);
  if (state.mto) params.set(P.bis, state.mto);
  if (state.sort !== DEFAULT_FILTERS.sort) params.set(P.sort, state.sort);
  if (state.ocr) params.set(P.ocr, "1");
  return params.toString();
}

// Komma-getrennten Mehrfachwert in eine bereinigte Liste zerlegen (leere
// Segmente raus, damit "?stadt=,Melle," sauber zu ["Melle"] wird).
function splitList(raw: string | null): string[] {
  if (!raw) return [];
  return raw.split(",").map((s) => s.trim()).filter(Boolean);
}

// Query-String (mit oder ohne "?") → vollständiger Filterzustand. Robust
// gegenüber Müll: unbekannte Sortierwerte fallen auf den Default zurück,
// fehlende Parameter bleiben auf ihren Defaults.
export function parseFilters(search: string): FilterState {
  const params = new URLSearchParams(
    search.startsWith("?") ? search.slice(1) : search
  );
  const sortRaw = params.get(P.sort);
  const sort = istSortValue(sortRaw) ? sortRaw : DEFAULT_FILTERS.sort;
  return {
    q: (params.get(P.q) ?? "").trim(),
    staedte: splitList(params.get(P.stadt)),
    gemeinden: splitList(params.get(P.gemeinde)),
    arten: splitList(params.get(P.art)),
    sdok: splitList(params.get(P.sdok)),
    status: splitList(params.get(P.status)),
    mehrheit: splitList(params.get(P.mehrheit)),
    dst: params.get(P.dst) ?? "",
    gremiumId: params.get(P.gremium) ?? "",
    mfrom: params.get(P.von) ?? "",
    mto: params.get(P.bis) ?? "",
    sort,
    ocr: params.get(P.ocr) === "1",
  };
}
