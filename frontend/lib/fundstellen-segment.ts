// Welcher Teil der Fundstellen im Dossier-Reiter „Im Volltext" gerade zu sehen
// ist: „Im Text genannt" oder „In Anwesenheitslisten" (Umschalter in
// app/components/PersonFundstellen.tsx, Trennung aus lib/fundstellen.ts).
//
// Vorher stand am Reiter die Summe, darunter „0 inhaltliche Nennungen" mit
// großem Leerzustand und ganz unten eingeklappt die Anwesenheitslisten — das
// las sich wie ein Fehler. Deshalb zeigt der Umschalter nie ein leeres Segment,
// solange das andere Treffer hat.

export type FundSegment = "inhalt" | "anwesenheit";

export function aktivesSegment(
  gewaehlt: FundSegment | null,
  anzahl: Record<FundSegment, number>
): FundSegment {
  if (gewaehlt && anzahl[gewaehlt] > 0) return gewaehlt;
  return anzahl.inhalt > 0 || anzahl.anwesenheit === 0 ? "inhalt" : "anwesenheit";
}
