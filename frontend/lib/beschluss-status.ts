// Der Beratungsstand einer Vorlage als Filter-Facette. Reine Logik, ohne
// React/DOM-Bezug (Vitest daneben); Schwester-Modul zu filter-sort.ts.
//
// Zwei Quellen, klar getrennt:
//   * WAS entschieden wurde, steht im Artefakt data/beschluss-status.json und
//     kommt aus der Pipeline (build_beschluss_status.py). Diese Datei rendert
//     es nur — die Fachlichkeit liegt in Python, damit sie nicht in zwei
//     Fassungen driftet (dieselbe Regel wie bei s3gremien._partei_zusatz).
//   * OB überhaupt schon beraten wurde, entsteht hier aus den Sitzungsterminen
//     der Beratungsfolge. Bewusst NICHT in Python: die Antwort hängt am
//     heutigen Datum und kippt um Mitternacht, während die Pipeline von 18 bis
//     8 Uhr stillsteht. Ein vorberechneter Wert wäre morgens bis zu 14 Stunden
//     falsch. Die Termine liegen ohnehin in jedem Client-Record, das kostet
//     also kein Byte Payload.

export type StatusEintrag = { ergebnis: string; mehrheit: string };
export type StatusMap = Record<string, StatusEintrag>;

/**
 * Der volle Artefakt-Eintrag, wie ihn NUR die Detailseite lädt.
 *
 * `beleg` ist das wörtliche Zitat aus dem Protokoll, das das Urteil trägt — es
 * wird beim Erzeugen maschinell gegen den Auszug geprüft (build_beschluss_status).
 * Es geht bewusst nicht in den Explorer-Payload: dort wären es Hunderte
 * Kilobyte auf einer Seite, deren Payload die erklärte Skalierungswand ist.
 */
export type BeschlussDetail = StatusEintrag & {
  stufe?: string;
  gremium?: string | null;
  sitzungsdatum?: string | null;
  beleg?: string;
  pdf_url?: string | null;
};

export type ErgebnisFacette =
  | "geplant"
  | "beraten"
  | "angenommen"
  | "abgelehnt"
  | "empfohlen"
  | "vertagt"
  | "zurueckgezogen"
  | "kenntnisnahme"
  | "verwiesen";

// Reihenfolge der Pillen: erst die beiden Zustände ohne Ergebnis (sie tragen
// den Großteil des Bestands), dann die Ergebnisse von der häufigsten zur
// seltensten Form.
export const ERGEBNIS_REIHENFOLGE: readonly ErgebnisFacette[] = [
  "geplant",
  "beraten",
  "angenommen",
  "empfohlen",
  "abgelehnt",
  "vertagt",
  "kenntnisnahme",
  "verwiesen",
  "zurueckgezogen",
];

export const ERGEBNIS_LABEL: Record<ErgebnisFacette, string> = {
  geplant: "noch nicht beraten",
  beraten: "beraten, Ergebnis offen",
  angenommen: "angenommen",
  empfohlen: "empfohlen",
  abgelehnt: "abgelehnt",
  vertagt: "vertagt",
  kenntnisnahme: "zur Kenntnis genommen",
  verwiesen: "verwiesen",
  zurueckgezogen: "zurückgezogen",
};

export const MEHRHEIT_REIHENFOLGE: readonly string[] = [
  "einstimmig",
  "mehrheitlich",
  "unklar",
];

export const MEHRHEIT_LABEL: Record<string, string> = {
  einstimmig: "einstimmig",
  mehrheitlich: "mehrheitlich",
  unklar: "nicht protokolliert",
};

type Beratungsstand = {
  vorlagenart?: string | null;
  beratungen?: { sitzungsdatum?: string | null }[] | null;
};

/** Trägt diese Vorlage überhaupt ein belegtes Ergebnis? */
function belegt(eintrag: StatusEintrag | undefined): boolean {
  return !!eintrag && eintrag.ergebnis !== "unklar";
}

/**
 * Die Ergebnis-Facette einer Vorlage, oder null für Arten ohne Entscheidung.
 *
 * `arten` kommt aus dem Artefakt, nicht aus einer TS-Kopie: sonst liefen die
 * Python- und die Frontend-Fassung beim nächsten neuen Vorlagentyp auseinander
 * und eine Art bekäme Einträge, würde aber nicht gezählt.
 */
export function ergebnisFacette(
  v: Beratungsstand,
  eintrag: StatusEintrag | undefined,
  heuteISO: string,
  arten: ReadonlySet<string>
): ErgebnisFacette | null {
  if (!arten.has((v.vorlagenart ?? "").trim())) return null;
  if (belegt(eintrag)) return eintrag!.ergebnis as ErgebnisFacette;
  // Ein „unklar" heißt: das Modell hat den Protokollabschnitt gesehen und
  // nichts Belastbares gefunden. Die Vorlage stand also in jedem Fall auf der
  // Tagesordnung, unabhängig davon, was die Termine sagen.
  if (eintrag) return "beraten";

  // Es zählt, ob IRGENDEINE Station schon gelaufen ist — nicht die letzte:
  // eine Vorlage, die im Ausschuss war und im Rat noch aussteht, ist beraten.
  // Undatierte Stationen entscheiden nichts (ein nichtöffentlich tagender
  // Verwaltungsausschuss hat in manchen Quellen nie einen Termin).
  const gelaufen = (v.beratungen ?? []).some(
    (b) => !!b.sitzungsdatum && b.sitzungsdatum < heuteISO
  );
  return gelaufen ? "beraten" : "geplant";
}

/**
 * Das Abstimmungsverhältnis — nur dort, wo ein Ergebnis belegt ist.
 *
 * Ohne diese Sperre zöge „unklar" den gesamten unbelegten Bestand an (rund
 * 2.000 Vorlagen) und die Facette sagte nichts mehr aus.
 */
export function mehrheitFacette(eintrag: StatusEintrag | undefined): string | null {
  if (!belegt(eintrag)) return null;
  return eintrag!.mehrheit || "unklar";
}

/**
 * Das Etikett auf der Karte: „einstimmig angenommen", „vertagt".
 *
 * null, wo nichts belegt ist. „Noch nicht beraten" und „beraten, Ergebnis
 * offen" bekommen bewusst KEIN Etikett — Abwesenheit von Wissen gehört in den
 * Filter, nicht als Aufkleber auf jede zweite Karte.
 */
export function badgeText(eintrag: StatusEintrag | undefined): string | null {
  if (!belegt(eintrag)) return null;
  const ergebnis = ERGEBNIS_LABEL[eintrag!.ergebnis as ErgebnisFacette] ?? eintrag!.ergebnis;
  const mehrheit = eintrag!.mehrheit;
  return mehrheit === "einstimmig" || mehrheit === "mehrheitlich"
    ? `${mehrheit} ${ergebnis}`
    : ergebnis;
}
