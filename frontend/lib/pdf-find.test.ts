import { describe, it, expect } from "vitest";
import {
  collectMatches,
  pagesWithMatches,
  selectEffectiveTerms,
  splitQuery,
  stepMatch,
} from "./pdf-find";

describe("splitQuery", () => {
  it("zerlegt eine Mehrwort-Eingabe in Einzelwoerter", () => {
    expect(splitQuery("Ostviertel Bahnhof")).toEqual(["Ostviertel", "Bahnhof"]);
  });

  it("kollabiert Whitespace-Laeufe und liefert bei Leereingabe nichts", () => {
    expect(splitQuery("  Ost   viertel \n Bahn ")).toEqual([
      "Ost",
      "viertel",
      "Bahn",
    ]);
    expect(splitQuery("")).toEqual([]);
    expect(splitQuery("   ")).toEqual([]);
  });
});

describe("collectMatches", () => {
  it("liefert Treffer in Dokumentreihenfolge (Seite, Item, Position)", () => {
    const pages = [
      [{ str: "Kirchhof" }, { str: "Kirchhof und Kirchhof" }],
      [{ str: "am Kirchhof" }],
    ];
    expect(collectMatches(pages, ["Kirchhof"])).toEqual([
      { pageIndex: 0, itemIndex: 0, start: 0, end: 8 },
      { pageIndex: 0, itemIndex: 1, start: 0, end: 8 },
      { pageIndex: 0, itemIndex: 1, start: 13, end: 21 },
      { pageIndex: 1, itemIndex: 0, start: 3, end: 11 },
    ]);
  });

  it("liefert keine Treffer bei unbekanntem Begriff oder leerer Eingabe", () => {
    const pages = [[{ str: "Kirchhof" }], [{ str: "Rathaus" }]];
    expect(collectMatches(pages, ["Rathausmarkt"])).toEqual([]);
    expect(collectMatches(pages, [])).toEqual([]);
    expect(collectMatches([], ["Kirchhof"])).toEqual([]);
  });

  // Wichtig fuer die Findbar: sie durchsucht ALLE Seiten, auch die noch nicht
  // gerenderten (der Textlayer wird vorab fuer alle Seiten geholt).
  it("findet einen Begriff, der nur auf der letzten Seite vorkommt", () => {
    const pages = [
      [{ str: "Deckblatt" }],
      [{ str: "Inhalt" }],
      [{ str: "Anlage zum Kirchhof" }],
    ];
    expect(collectMatches(pages, ["Kirchhof"])).toEqual([
      { pageIndex: 2, itemIndex: 0, start: 11, end: 19 },
    ]);
    expect(pagesWithMatches(collectMatches(pages, ["Kirchhof"]))).toEqual([3]);
  });
});

describe("collectMatches (Ueberlappung)", () => {
  // /terms liefert bei Mehrwort-Eingabe die ganze Phrase UND die Einzelwoerter.
  // Alle drei markieren dieselbe Textstelle — ohne Aufloesung zaehlte die
  // Findbar denselben Treffer mehrfach ("3/7" waere falsch).
  it("faltet Phrase + Einzelwoerter an derselben Stelle zu EINEM Treffer", () => {
    const pages = [[{ str: "Am Ost viertel" }]];
    expect(collectMatches(pages, ["Ost viertel", "Ost", "viertel"])).toEqual([
      { pageIndex: 0, itemIndex: 0, start: 3, end: 14 },
    ]);
  });

  it("laesst zwei echte, getrennte Vorkommen zwei Treffer bleiben", () => {
    const pages = [
      [{ str: "Ost viertel und Ostviertel" }],
      [{ str: "noch ein Ostviertel" }],
    ];
    expect(collectMatches(pages, ["Ost viertel", "Ostviertel"])).toEqual([
      { pageIndex: 0, itemIndex: 0, start: 0, end: 11 },
      { pageIndex: 0, itemIndex: 0, start: 16, end: 26 },
      { pageIndex: 1, itemIndex: 0, start: 9, end: 19 },
    ]);
  });

  it("bei Teilueberlappung gewinnt der laengere Treffer", () => {
    const pages = [[{ str: "Ostviertelbahn faehrt" }]];
    expect(collectMatches(pages, ["Ostviertel", "viertelbahn"])).toEqual([
      { pageIndex: 0, itemIndex: 0, start: 3, end: 14 },
    ]);
  });
});

describe("pagesWithMatches", () => {
  it("liefert 1-basierte Seitenzahlen, dedupliziert und aufsteigend", () => {
    const matches = [
      { pageIndex: 4, itemIndex: 0, start: 0, end: 3 },
      { pageIndex: 1, itemIndex: 2, start: 5, end: 8 },
      { pageIndex: 4, itemIndex: 9, start: 1, end: 4 },
      { pageIndex: 0, itemIndex: 0, start: 0, end: 3 },
    ];
    expect(pagesWithMatches(matches)).toEqual([1, 2, 5]);
  });
});

describe("stepMatch", () => {
  it("geht vorwaerts und laeuft am Ende auf den ersten Treffer um", () => {
    expect(stepMatch(0, 7, 1)).toBe(1);
    expect(stepMatch(6, 7, 1)).toBe(0);
  });

  it("geht rueckwaerts und laeuft am Anfang auf den letzten Treffer um", () => {
    expect(stepMatch(3, 7, -1)).toBe(2);
    expect(stepMatch(0, 7, -1)).toBe(6);
  });

  // Ohne Treffer gibt es keinen aktiven Index; die Findbar zeigt dann gar
  // keinen Zaehler. 0 statt NaN/-1, damit ein versehentlicher Klick auf ‹ ›
  // nichts kaputt macht.
  it("liefert 0, wenn es keine Treffer gibt", () => {
    expect(stepMatch(0, 0, 1)).toBe(0);
    expect(stepMatch(0, 0, -1)).toBe(0);
  });
});

describe("selectEffectiveTerms", () => {
  // /terms liefert Varianten „auf Verdacht" (Bindestrich weg, zusammen,
  // Einzelwoerter). Markiert werden nur die, die im Dokument wirklich etwas
  // treffen — sonst wuerde eine Unsinns-Variante die Trefferliste aufblaehen.
  it("wirft Varianten ohne Treffer raus und behaelt die treffenden in Reihenfolge", () => {
    const pages = [[{ str: "Das Ostviertel" }], [{ str: "am Bahnhof" }]];
    expect(
      selectEffectiveTerms(pages, [
        "Ost-viertel",
        "Rathausmarkt",
        "Bahnhof",
        "Zoo",
      ])
    ).toEqual(["Ost-viertel", "Bahnhof"]);
  });

  it("liefert eine leere Liste, wenn keine einzige Variante trifft", () => {
    const pages = [[{ str: "Das Ostviertel" }]];
    expect(selectEffectiveTerms(pages, ["Rathausmarkt", "Zoo"])).toEqual([]);
  });
});
