import { describe, it, expect } from "vitest";
import { kommunenAus, topFacetten } from "./kommunen-liste";

describe("kommunenAus speist sich aus BEIDEN Indexen", () => {
  // Manches Amt stellt keine Sitzungsvorlagen ein, sondern je Sitzung nur
  // Bekanntmachung und Niederschrift. Solange die Liste allein aus
  // `explorer.json` kam, fehlte so ein Amt im Gebiets-Modal vollstaendig:
  // nicht auswaehlbar, nicht mitgezaehlt, weggefiltert.
  it("nimmt eine Kommune auf, die NUR Sitzungen liefert", () => {
    const vorlagen = [{ slug: "lindenstadt", stadt: "Stadt Lindenstadt" }];
    const sitzungen = [{ slug: "probemark", stadt: "Amt Probemark", kommune: "Gemeinde Probemark" }];
    expect(topFacetten(kommunenAus([...vorlagen, ...sitzungen])))
      .toEqual(["Amt Probemark", "Stadt Lindenstadt"]);
  });

  it("zaehlt eine Kommune nicht doppelt, die in beiden Indexen steht", () => {
    const recs = [
      { slug: "lindenstadt", stadt: "Stadt Lindenstadt" },
      { slug: "lindenstadt", stadt: "Stadt Lindenstadt" },
    ];
    expect(topFacetten(kommunenAus(recs))).toEqual(["Stadt Lindenstadt"]);
  });
});

describe("kommunenAus", () => {
  it("sammelt die Top-Facetten alphabetisch und ohne Dubletten", () => {
    const recs = [
      { slug: "melle", stadt: "Melle" },
      { slug: "musterstadt", stadt: "Musterstadt" },
      { slug: "melle", stadt: "Melle" },
    ];
    expect(topFacetten(kommunenAus(recs))).toEqual(["Melle", "Musterstadt"]);
  });

  it("kollabiert Samtgemeinde-Records auf die Top-Facette samt Mitgliedern", () => {
    const recs = [
      { slug: "fuerstenau", stadt: "Fürstenau", kommune: "Gemeinde Berge" },
      { slug: "fuerstenau", stadt: "Fürstenau", kommune: "Samtgemeinde Fürstenau" },
    ];
    const out = kommunenAus(recs);
    expect(topFacetten(out)).toEqual(["Samtgemeinde Fürstenau"]);
    expect(out[0].mitglieder).toContain("Gemeinde Berge");
  });

  it("lässt gewöhnliche Städte ohne Mitglieder", () => {
    expect(kommunenAus([{ slug: "melle", stadt: "Melle" }])[0].mitglieder).toEqual([]);
  });

  it("überspringt Records ohne Stadt", () => {
    expect(kommunenAus([{ slug: "x", stadt: null }])).toEqual([]);
  });

  it("schlüsselt ein Amt aus den Daten auf (Amtsebene zuerst)", () => {
    const recs = [
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde List auf Sylt" },
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Amt Landschaft Sylt" },
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Hörnum" },
    ];
    const out = kommunenAus(recs);
    expect(topFacetten(out)).toEqual(["Amt Landschaft Sylt"]);
    expect(out[0].mitglieder).toEqual([
      "Amt Landschaft Sylt",
      "Gemeinde Hörnum",
      "Gemeinde List auf Sylt",
    ]);
  });

  it("lässt ein Amt ohne zweite Gemeinde als gewöhnliche Stadt stehen", () => {
    const recs = [{ slug: "itzehoeland", stadt: "Amt Itzehoe-Land", kommune: "Gemeinde Kleve" }];
    expect(kommunenAus(recs)[0]).toEqual({ top: "Amt Itzehoe-Land", mitglieder: [] });
  });

  it("sortiert deutsch (Umlaute nicht ans Ende)", () => {
    const recs = [
      { slug: "z", stadt: "Zwischenahn" },
      { slug: "o", stadt: "Österreich" },
      { slug: "a", stadt: "Aachen" },
    ];
    expect(topFacetten(kommunenAus(recs))).toEqual(["Aachen", "Österreich", "Zwischenahn"]);
  });
});
