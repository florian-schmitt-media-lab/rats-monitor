import type { Vorlage } from "./explorer-data";
import { buildEntityChipsMap } from "./entities";
import { buildPersonLookup, buildSummarySegmentsMap } from "./summary-person-links";

// Der Anreicherungs-Schritt, den `/explorer` seit jeher vor dem Rendern macht:
// Kurzzusammenfassung anheften, Mandatstraeger-Namen darin verlinken,
// Themen-Chips je Vorlage bauen.
//
// **Warum das ein eigenes Modul ist.** Seit dem Zeit-Split gibt es ZWEI
// Speisewege in denselben Explorer: die Seite (das Aktuell-Fenster) und
// `/api/explorer-archiv` (der Rest). Bleibt der Join in `page.tsx`, zeigt
// dieselbe Vorlage im Archiv keine verlinkten Namen und keine Chips — und
// niemand merkt es, weil beide Ansichten fuer sich plausibel aussehen. Es ist
// dieselbe Lehre wie auf der Python-Seite bei `s3gremien._partei_zusatz` und
// `aemter.py`: eine Regel, mehrere Speisewege.

export type Anreicherung = {
  vorlagen: Vorlage[];
  summarySegments: ReturnType<typeof buildSummarySegmentsMap>;
  entityChips: ReturnType<typeof buildEntityChipsMap>;
};

export function reichereAn(
  vorlagen: Vorlage[],
  quellen: {
    summaries: Record<string, string>;
    personIndex: Parameters<typeof buildPersonLookup>[0];
    entitiesByDoc: Parameters<typeof buildEntityChipsMap>[1];
    publicBase: string;
  },
): Anreicherung {
  // Kurzzusammenfassung (data/summaries.json) per id anheften. Nur wo eine
  // existiert -> neues Objekt (der Loader-Cache bleibt unangetastet), alle
  // anderen Eintraege unveraendert durchreichen.
  const withSummaries = vorlagen.map((v) =>
    quellen.summaries[v.id] ? { ...v, kurzzusammenfassung: quellen.summaries[v.id] } : v,
  );
  // Mandatstraeger-Namen serverseitig verlinken + Fraktions-/Amts-Zusatz
  // anheften (kein LLM, rueckwirkend). Join ueber vorlage.stadt (NICHT
  // kommune — Personen tragen nur die Portal-Stadt). Fehlender/leerer
  // Personen-Index -> leere Map (Karten fallen still auf parseBold zurueck).
  const personLookup = buildPersonLookup(quellen.personIndex);
  return {
    vorlagen: withSummaries,
    summarySegments: buildSummarySegmentsMap(withSummaries, personLookup),
    // Themen-Chips je Vorlage (max 3, nur id/typ/name — Payload klein halten).
    // Fehlt entities-bydoc.json, ist die Map leer -> Karten ohne Chips.
    entityChips: buildEntityChipsMap(vorlagen, quellen.entitiesByDoc, quellen.publicBase),
  };
}
