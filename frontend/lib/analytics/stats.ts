// Reine Formung der Tages-Aggregate für die Statistik-Seite: Summen über den
// Zeitraum, Tages-Reihen fürs Balkendiagramm, beschriftete Zeilen für die
// Kategorie-Balken.
//
// **Was hier NICHT steht:** die Kennzahl-Definitionen. WAU, Funnel, Arbeitszeit,
// Rhythmus und Archiv-Tiefe liegen in `kennzahlen.ts`, weil sie fachliche
// Vorschriften der SPEC sind und einzeln verteidigt werden müssen. Dieses Modul
// ist nur die Rechen-Handreichung: addieren, sortieren, beschriften.
//
// **Das alte `SegmentCounts {anon, auth}` ist ersatzlos weg.** Seit die App
// komplett anmeldepflichtig ist (2026-08-11), gibt es keine anonymen Zugriffe
// mehr; `anon` war ein Feld, das per Definition null blieb, und der „Anteil
// eingeloggt" war dauerhaft 100 %. Eine Zahl, die nichts unterscheidet, gehört
// nicht auf eine Seite, die Entscheidungen tragen soll.

import type { TagesAggregat, VersandZaehler } from "./rollup-lesen";

export type RangeTotals = {
  /** Seitenaufrufe je ROHEM Pfad-Segment; das Label macht die Registry. */
  seiten: Record<string, number>;
  /** Feature-Zähler je ROHEM Event-Namen. */
  features: Record<string, number>;
  suchen: number;
  logins: number;
  klicksMail: number;
  /** Mail-Klicks je Abo-Art; `unbekannt` = Klicks aus Tokens ohne Art. */
  klicksMailJeArt: { thema: number; person: number; unbekannt: number };
  /** Tagessummen. `empfaenger*` sind damit Empfänger-TAGE, keine distinct
   *  Personen, und `empfaenger` ist nicht die Summe der Art-Empfänger. */
  versand: VersandZaehler;
};

const VERSAND_FELDER = [
  "mails",
  "empfaenger",
  "dokumente",
  "mails_thema",
  "mails_person",
  "empfaenger_thema",
  "empfaenger_person",
  "dokumente_thema",
  "dokumente_person",
] as const satisfies readonly (keyof VersandZaehler)[];

function addiereIn(ziel: Record<string, number>, quelle: Record<string, number>): void {
  for (const [schluessel, wert] of Object.entries(quelle)) {
    ziel[schluessel] = (ziel[schluessel] ?? 0) + wert;
  }
}

export function sumRange(aggregate: TagesAggregat[]): RangeTotals {
  const totals: RangeTotals = {
    seiten: {},
    features: {},
    suchen: 0,
    logins: 0,
    klicksMail: 0,
    klicksMailJeArt: { thema: 0, person: 0, unbekannt: 0 },
    versand: Object.fromEntries(VERSAND_FELDER.map((f) => [f, 0])) as VersandZaehler,
  };
  for (const agg of aggregate) {
    addiereIn(totals.seiten, agg.seiten);
    addiereIn(totals.features, agg.features);
    totals.suchen += agg.suchen;
    totals.logins += agg.logins;
    totals.klicksMail += agg.klicksMail.gesamt;
    totals.klicksMailJeArt.thema += agg.klicksMail.jeArt.thema;
    totals.klicksMailJeArt.person += agg.klicksMail.jeArt.person;
    totals.klicksMailJeArt.unbekannt += agg.klicksMail.jeArt.unbekannt;
    for (const feld of VERSAND_FELDER) totals.versand[feld] += agg.versand[feld];
  }
  return totals;
}

export function recordTotal(rec: Record<string, number>): number {
  return Object.values(rec).reduce((s, v) => s + v, 0);
}

export function seriesByDay(
  aggregate: TagesAggregat[],
  pick: (agg: TagesAggregat) => number,
): { date: string; value: number }[] {
  return aggregate.map((agg) => ({ date: agg.tag, value: pick(agg) }));
}

export type ZaehlerZeile = { key: string; label: string; value: number };

/**
 * Zähler-Karte zu beschrifteten Zeilen, absteigend sortiert.
 *
 * Die Beschriftung kommt als Funktion herein statt als Tabelle, weil es zwei
 * Registries gibt (Bereiche und Features) und beide dieselbe „unbekannt: X"-
 * Regel tragen. Sortiert wird nach Wert, bei Gleichstand nach Label — ohne
 * diesen zweiten Schlüssel tanzten Zeilen mit gleicher Zahl von Aufruf zu
 * Aufruf durcheinander, weil die Reihenfolge im JSON nicht garantiert ist.
 */
export function beschrifteZaehler(
  rec: Record<string, number>,
  label: (key: string) => string,
): ZaehlerZeile[] {
  return Object.entries(rec)
    .map(([key, value]) => ({ key, label: label(key), value }))
    .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label, "de"));
}
