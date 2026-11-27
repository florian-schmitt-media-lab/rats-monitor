import { describe, it, expect } from "vitest";
import { amtFuerStadt, hoechstesAmt, searchPersonIndex, type PersonIndexEntry } from "./personen";

// Fabrik mit denselben Pflichtfeldern wie in personen-liste.test.ts.
function IX(over: Partial<PersonIndexEntry>): PersonIndexEntry {
  return {
    canonical_id: "p-" + (over.name ?? "x").replace(/\W/g, "").toLowerCase(),
    name: "Anna Weber",
    fraktionen: [],
    kommunen: ["Musterstadt"],
    hat_foto: false,
    ...over,
  };
}

describe("hoechstesAmt", () => {
  it("nimmt das wichtigste Amt über alle Kommunen", () => {
    const e = IX({
      kommunen: ["Musterstadt", "Landkreis Osnabrück"],
      aemter_je_kommune: {
        "Landkreis Osnabrück": { amt: "Ausschussvorsitzende", rang: 5 },
        Musterstadt: { amt: "Bürgermeisterin", rang: 1 },
      },
    });
    expect(hoechstesAmt(e)).toEqual({ amt: "Bürgermeisterin", rang: 1, stadt: "Musterstadt" });
  });

  it("liefert null ohne Amt — und ohne das Feld (Alt-Index)", () => {
    expect(hoechstesAmt(IX({}))).toBeNull();
    expect(hoechstesAmt(IX({ aemter_je_kommune: {} }))).toBeNull();
  });

  it("entscheidet bei gleichem Rang deterministisch", () => {
    const e = IX({
      aemter_je_kommune: {
        Melle: { amt: "Ortsbürgermeister", rang: 1 },
        Bohmte: { amt: "Bürgermeister", rang: 1 },
      },
    });
    expect(hoechstesAmt(e)?.amt).toBe("Bürgermeister");
  });
});

describe("amtFuerStadt", () => {
  const e = IX({
    aemter_je_kommune: {
      Musterstadt: { amt: "Bürgermeisterin", rang: 1 },
      Melle: { amt: "Ausschussvorsitzender", rang: 5 },
    },
  });

  it("gibt das Amt der genannten Kommune", () => {
    expect(amtFuerStadt(e, "Musterstadt", 3)).toBe("Bürgermeisterin");
  });

  it("schweigt, wenn das Amt unterhalb der Schranke liegt", () => {
    // Im Fließtext einer Zusammenfassung sagt "(Ausschussvorsitzender)" ohne
    // den Ausschussnamen nichts — dort bleibt es beim Fraktionszusatz.
    expect(amtFuerStadt(e, "Melle", 3)).toBeNull();
  });

  it("schweigt für eine Kommune ohne Amt und für einen Alt-Index", () => {
    expect(amtFuerStadt(e, "Bramsche", 3)).toBeNull();
    expect(amtFuerStadt(IX({}), "Musterstadt", 3)).toBeNull();
  });
});

describe("Suche", () => {
  it("findet eine Person über ihr Amt", () => {
    const index = [
      IX({ name: "Gesa Tiedemann", aemter_je_kommune: { Musterstadt: { amt: "Bürgermeisterin", rang: 1 } } }),
      IX({ name: "Anna Weber" }),
    ];
    expect(searchPersonIndex(index, "Bürgermeisterin").map((e) => e.name)).toEqual([
      "Gesa Tiedemann",
    ]);
    // umlaut-tolerant wie jedes andere Suchfeld
    expect(searchPersonIndex(index, "buergermeisterin")).toHaveLength(1);
  });
});
