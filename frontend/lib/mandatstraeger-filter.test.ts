import { describe, expect, test } from "vitest";
import { facetten, filtere, istGefiltert, LEERER_FILTER, type FilterZustand } from "./mandatstraeger-filter";
import type { MandatstraegerZeile } from "./mandatstraeger";

function zeile(id: string, name: string, extra: Partial<MandatstraegerZeile> = {}): MandatstraegerZeile {
  return {
    id, name, anzeige: name, status: "amtierend", kommunen: ["Musterstadt"], ort: "Musterstadt",
    fraktionen: [], raenge: [], gremien: [], ...extra,
  };
}

const ZEILEN: MandatstraegerZeile[] = [
  zeile("p-1", "Anna Zander", { fraktionen: ["CDU"], raenge: [4], kommunen: ["Melle"], email: "a@x.de", gremien: ["melle:rat"] }),
  zeile("p-2", "Bert Abel", { fraktionen: ["SPD"], raenge: [1], foto: "f.jpg", gremien: ["os:rat"] }),
  zeile("p-3", "Carla Meyer", { fraktionen: ["CDU"], raenge: [], kommunen: ["Stadt Fürstenau"], gremien: ["os:rat"] }),
  zeile("p-4", "Dora Früh", { status: "ehemalig", fraktionen: ["CDU"] }),
  zeile("p-5", "Emil Bald", { status: "gewaehlt", ab: "2026-11-01", fraktionen: ["Grüne"] }),
];

const ctx = { gebiet: null, beobachtet: new Set<string>(["p-3"]) };
const mit = (f: Partial<FilterZustand>) => ({ ...LEERER_FILTER, ...f });
const namen = (z: MandatstraegerZeile[]) => z.map((x) => x.name);

describe("filtere", () => {
  test("ohne Filter: Amtierende und Gewählte, nach Nachname", () => {
    expect(namen(filtere(ZEILEN, LEERER_FILTER, ctx))).toEqual([
      "Bert Abel", "Emil Bald", "Carla Meyer", "Anna Zander",
    ]);
  });

  test("Fraktion und Amt wirken zusammen", () => {
    expect(namen(filtere(ZEILEN, mit({ fraktionen: ["CDU"], raenge: [4] }), ctx))).toEqual(["Anna Zander"]);
  });

  test("Kommune über die Top-Facette: Samtgemeinde Fürstenau trifft Stadt Fürstenau", () => {
    expect(namen(filtere(ZEILEN, mit({ kommunen: ["Samtgemeinde Fürstenau"] }), ctx))).toEqual(["Carla Meyer"]);
  });

  test("ohne Kommunen-Filter gilt das persönliche Gebiet, „ganzes Gebiet“ hebt es auf", () => {
    const nurMelle = { ...ctx, gebiet: new Set(["Melle"]) };
    expect(namen(filtere(ZEILEN, LEERER_FILTER, nurMelle))).toEqual(["Anna Zander"]);
    expect(filtere(ZEILEN, mit({ ganzesGebiet: true }), nurMelle)).toHaveLength(4);
  });

  test("Status ehemalig, Merkmale Foto, Kontakt, Beobachtet", () => {
    expect(namen(filtere(ZEILEN, mit({ status: ["ehemalig"] }), ctx))).toEqual(["Dora Früh"]);
    expect(namen(filtere(ZEILEN, mit({ merkmale: ["foto"] }), ctx))).toEqual(["Bert Abel"]);
    expect(namen(filtere(ZEILEN, mit({ merkmale: ["kontakt"] }), ctx))).toEqual(["Anna Zander"]);
    expect(namen(filtere(ZEILEN, mit({ merkmale: ["beobachtet"] }), ctx))).toEqual(["Carla Meyer"]);
  });

  test("Gremium und Suche (jedes Wort, umlauttolerant)", () => {
    expect(namen(filtere(ZEILEN, mit({ gremium: "os:rat" }), ctx))).toEqual(["Bert Abel", "Carla Meyer"]);
    expect(namen(filtere(ZEILEN, mit({ q: "meyer furstenau" }), ctx))).toEqual(["Carla Meyer"]);
  });
});

describe("facetten", () => {
  test("zählt je Rubrik unter den übrigen Filtern", () => {
    const f = facetten(ZEILEN, mit({ fraktionen: ["CDU"] }), ctx);
    // Fraktion zählt ohne den eigenen Filter, alle Amtierenden und Gewählten
    expect(f.fraktionen).toEqual([
      { wert: "CDU", anzahl: 2 },
      { wert: "Grüne", anzahl: 1 },
      { wert: "SPD", anzahl: 1 },
    ]);
    // Amt zählt mit dem Fraktionsfilter
    expect(f.raenge).toEqual([{ wert: 4, anzahl: 1 }]);
    expect(f.kommunen).toEqual([
      { wert: "Melle", anzahl: 1 },
      { wert: "Samtgemeinde Fürstenau", anzahl: 1 },
    ]);
  });
});

test("istGefiltert: Suche oder eine Rubrik", () => {
  expect(istGefiltert(LEERER_FILTER)).toBe(false);
  expect(istGefiltert(mit({ q: "  " }))).toBe(false);
  expect(istGefiltert(mit({ q: "ab" }))).toBe(true);
  expect(istGefiltert(mit({ merkmale: ["foto"] }))).toBe(true);
});
