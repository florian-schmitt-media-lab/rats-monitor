import { describe, it, expect } from "vitest";
import {
  ankerPunkte,
  ankerWoerter,
  besterTreffer,
  seitenText,
  stelleFuerLink,
} from "./fundstelle-sprung";

// Ein Protokoll, wie es real aussieht: Seite 1 die Anwesenheitsliste, Seite 2
// die Wortmeldung. Genau dieser Fall ging vorher schief.
const SEITE_1 = [
  { str: "Niederschrift über die Sitzung des Ausschusses für Umwelt und Energie" },
  { str: "Anwesend: KA Abendroth, KA Meyer, KA Schulze, KA Wilkens, KA Kramer" },
];
const SEITE_2 = [
  { str: "Zu Punkt 5 der Tagesordnung berichtet die Verwaltung über den Stand." },
  { str: "KA Abendroth fragt, ob es in der Vergangenheit Überlegungen gegeben habe," },
  { str: "das Gelände anders zu nutzen." },
];
const SEITEN = [SEITE_1, SEITE_2];

// So kommt das Snippet aus dem Such-Service: mit Marker-Zeichen und
// Auslassungspunkten.
const SNIPPET = "…KA Abendroth fragt, ob es in der Vergangenheit Überlegungen gegeben habe, das…";

// Die Treffer, wie collectMatches sie liefert (Seite, Item, Startposition).
const TREFFER = [
  { pageIndex: 0, itemIndex: 1, start: 13 }, // Anwesenheitsliste
  { pageIndex: 1, itemIndex: 1, start: 3 }, // die Wortmeldung
];

describe("ankerWoerter", () => {
  it("nimmt die charakteristischen Wörter, ohne den Namen", () => {
    const w = ankerWoerter(SNIPPET, "Abendroth");

    expect(w).toContain("vergangenheit");
    expect(w).toContain("überlegungen");
    // Der Name steht an JEDER Kandidatenstelle und unterscheidet deshalb nichts.
    expect(w).not.toContain("abendroth");
  });

  it("wirft kurze Wörter weg", () => {
    // „der", „und", „ob" stehen auf jeder Seite und verwässern das Zählen.
    expect(ankerWoerter("Es ist ob und der Sache", "")).toEqual(["sache"]);
  });

  it("entfernt die Marker der Suche", () => {
    expect(ankerWoerter("Sanierung Freibad", "")).toEqual([
      "sanierung",
      "freibad",
    ]);
  });

  it("dedupliziert", () => {
    expect(ankerWoerter("Ausschuss Ausschuss Sitzung", "")).toEqual([
      "ausschuss",
      "sitzung",
    ]);
  });

  it("verträgt Leeres", () => {
    expect(ankerWoerter("", "Meyer")).toEqual([]);
  });
});

describe("besterTreffer", () => {
  it("springt auf die zitierte Stelle, nicht auf die Anwesenheitsliste", () => {
    // Der ganze Punkt der Übung.
    const anker = ankerWoerter(SNIPPET, "Abendroth");

    expect(besterTreffer(TREFFER, SEITEN, anker)).toBe(1);
  });

  it("bleibt beim ersten Treffer, wenn das Snippet fehlt", () => {
    expect(besterTreffer(TREFFER, SEITEN, [])).toBe(0);
  });

  it("bleibt beim ersten Treffer, wenn kein Anker irgendwo passt", () => {
    // Lieber das alte Verhalten als ein Sprung ins Blaue.
    expect(besterTreffer(TREFFER, SEITEN, ["schwimmbadsanierung"])).toBe(0);
  });

  it("nimmt bei Gleichstand den früheren Treffer", () => {
    const seiten = [
      [{ str: "Kramer nennt die Sanierung" }],
      [{ str: "Kramer nennt die Sanierung" }],
    ];
    const treffer = [
      { pageIndex: 0, itemIndex: 0, start: 0 },
      { pageIndex: 1, itemIndex: 0, start: 0 },
    ];

    expect(besterTreffer(treffer, seiten, ["sanierung"])).toBe(0);
  });

  it("verträgt leere Trefferlisten und fehlende Seiten", () => {
    expect(besterTreffer([], SEITEN, ["sanierung"])).toBe(0);
    expect(besterTreffer(TREFFER, [], ["sanierung"])).toBe(0);
  });

  it("findet die Stelle auch weit hinten im Dokument", () => {
    const fuellSeiten = Array.from({ length: 12 }, () => [
      { str: "KA Abendroth nimmt an der Sitzung teil." },
    ]);
    const seiten = [...fuellSeiten, SEITE_2];
    const treffer = [
      ...fuellSeiten.map((_, i) => ({ pageIndex: i, itemIndex: 0, start: 3 })),
      { pageIndex: 12, itemIndex: 1, start: 3 },
    ];

    expect(besterTreffer(treffer, seiten, ankerWoerter(SNIPPET, "Abendroth"))).toBe(12);
  });
});

describe("ankerPunkte", () => {
  it("zählt nur im Umfeld der Stelle", () => {
    const text = `${"x".repeat(1000)} sanierung ${"y".repeat(1000)}`;

    expect(ankerPunkte(text, 1005, ["sanierung"])).toBe(1);
    expect(ankerPunkte(text, 5, ["sanierung"])).toBe(0);
  });

  it("ist ohne Anker punktlos", () => {
    expect(ankerPunkte("beliebiger text", 3, [])).toBe(0);
  });
});

describe("seitenText", () => {
  it("fügt die Items mit Leerzeichen zusammen und normiert die Schreibung", () => {
    expect(seitenText([{ str: "Der Rat" }, { str: "Beschließt" }])).toBe(
      "der rat beschließt"
    );
  });
});

describe("stelleFuerLink", () => {
  it("räumt Marker, Auslassungspunkte und Umbrüche weg", () => {
    expect(stelleFuerLink("…KA Abendroth  fragt,\nob es…")).toBe(
      "KA Abendroth fragt, ob es"
    );
  });

  it("kürzt an einer Wortgrenze", () => {
    // Ein abgeschnittenes Wort wäre als Anker schlimmer als keines: es fände
    // nirgends etwas.
    const lang = "Sanierung des Freibads in der Samtgemeinde Bersenbrück mit allen Anlagen";
    const kurz = stelleFuerLink(lang, 30);

    expect(lang.startsWith(kurz)).toBe(true);
    expect(kurz.endsWith(" ")).toBe(false);
    expect(kurz).toBe("Sanierung des Freibads in der");
  });

  it("lässt kurze Snippets unverändert", () => {
    expect(stelleFuerLink("kurz und knapp")).toBe("kurz und knapp");
  });

  it("verträgt Leeres", () => {
    expect(stelleFuerLink("")).toBe("");
  });
});
