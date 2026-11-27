import { describe, expect, it } from "vitest";
import { sumRange, recordTotal, seriesByDay, beschrifteZaehler } from "./stats";
import { normalisiereTagesAggregat, type TagesAggregat } from "./rollup-lesen";

function tag(t: string, teil: Record<string, unknown>): TagesAggregat {
  return normalisiereTagesAggregat(teil, t);
}

const TAGE = [
  tag("2026-08-23", {
    nutzer: ["a"],
    seiten: { explorer: 4, vorlage: 1 },
    features: { pdf_opened: 2 },
    suchen: 3,
    logins: 1,
    klicksMail: { gesamt: 2, jeMail: {} },
    versand: { mails: 5, empfaenger: 2, dokumente: 7 },
  }),
  tag("2026-08-24", {
    nutzer: ["a", "b"],
    seiten: { explorer: 6 },
    features: { pdf_opened: 1, filter_used: 9 },
    suchen: 1,
    logins: 2,
    klicksMail: { gesamt: 1, jeMail: {} },
    versand: { mails: 1, empfaenger: 1, dokumente: 1 },
  }),
];

describe("sumRange", () => {
  it("summiert Seiten, Features und die schlichten Zähler über alle Tage", () => {
    const totals = sumRange(TAGE);
    expect(totals.seiten).toEqual({ explorer: 10, vorlage: 1 });
    expect(totals.features).toEqual({ pdf_opened: 3, filter_used: 9 });
    expect(totals.suchen).toBe(4);
    expect(totals.logins).toBe(3);
    expect(totals.klicksMail).toBe(3);
    expect(totals.versand).toMatchObject({ mails: 6, empfaenger: 3, dokumente: 8 });
  });

  it("summiert Versand und Klicks je Abo-Art", () => {
    const totals = sumRange([
      tag("2026-08-23", {
        klicksMail: { gesamt: 4, jeMail: {}, jeArt: { thema: 2, person: 1, unbekannt: 1 } },
        versand: {
          mails: 5, empfaenger: 3, dokumente: 7,
          mails_thema: 3, mails_person: 2,
          empfaenger_thema: 2, empfaenger_person: 2,
          dokumente_thema: 5, dokumente_person: 2,
        },
      }),
      tag("2026-08-24", {
        klicksMail: { gesamt: 1, jeMail: {}, jeArt: { person: 1 } },
        versand: {
          mails: 1, empfaenger: 1, dokumente: 4,
          mails_person: 1, empfaenger_person: 1, dokumente_person: 4,
        },
      }),
    ]);
    expect(totals.versand).toEqual({
      mails: 6, empfaenger: 4, dokumente: 11,
      mails_thema: 3, mails_person: 3,
      empfaenger_thema: 2, empfaenger_person: 3,
      dokumente_thema: 5, dokumente_person: 6,
    });
    expect(totals.klicksMailJeArt).toEqual({ thema: 2, person: 2, unbekannt: 1 });
  });

  it("gibt für leere Eingabe leere Totals statt undefined", () => {
    const totals = sumRange([]);
    expect(totals.seiten).toEqual({});
    expect(totals.features).toEqual({});
    expect(totals.suchen).toBe(0);
    expect(totals.versand).toEqual({
      mails: 0, empfaenger: 0, dokumente: 0,
      mails_thema: 0, mails_person: 0,
      empfaenger_thema: 0, empfaenger_person: 0,
      dokumente_thema: 0, dokumente_person: 0,
    });
    expect(totals.klicksMailJeArt).toEqual({ thema: 0, person: 0, unbekannt: 0 });
  });
});

describe("recordTotal", () => {
  it("summiert alle Zähler eines Records", () => {
    expect(recordTotal({ a: 1, b: 2 })).toBe(3);
    expect(recordTotal({})).toBe(0);
  });
});

describe("seriesByDay", () => {
  it("gibt je Tag den ausgewählten Zähler in Datums-Reihenfolge", () => {
    expect(seriesByDay(TAGE, (a) => a.suchen)).toEqual([
      { date: "2026-08-23", value: 3 },
      { date: "2026-08-24", value: 1 },
    ]);
  });
});

describe("beschrifteZaehler", () => {
  it("sortiert absteigend und beschriftet über die Registry", () => {
    const zeilen = beschrifteZaehler(
      { explorer: 3, vorlage: 9 },
      (k) => (k === "explorer" ? "Explorer" : `unbekannt: ${k}`),
    );
    expect(zeilen).toEqual([
      { key: "vorlage", label: "unbekannt: vorlage", value: 9 },
      { key: "explorer", label: "Explorer", value: 3 },
    ]);
  });

  it("sortiert bei Gleichstand alphabetisch nach dem Label", () => {
    const zeilen = beschrifteZaehler({ b: 1, a: 1 }, (k) => k.toUpperCase());
    expect(zeilen.map((z) => z.key)).toEqual(["a", "b"]);
  });
});
