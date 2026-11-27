import { describe, it, expect } from "vitest";
import { resultCounts } from "./result-counts";

describe("resultCounts — Browse-Modus (keine Suche)", () => {
  it("zeigt die Vorlagenzahl unter 'angezeigt'", () => {
    expect(resultCounts(1284, 0, false)).toEqual({
      zahl: "1.284",
      label: "angezeigt",
    });
  });

  it("zaehlt Sitzungsunterlagen mit, sobald welche in der Liste stehen", () => {
    // Seit der Umstellung auf EINE gruppierte Trefferliste stehen im
    // Browse-Modus (Doktyp-Pille ohne Suchbegriff) Vorlagen und
    // Sitzungsunterlagen untereinander. "1.284 angezeigt" ueber einer Liste mit
    // 1.484 Karten waere schlicht falsch.
    expect(resultCounts(1284, 200, false)).toEqual({
      zahl: "1.484",
      label: "angezeigt",
    });
  });
});

describe("resultCounts — aktive Suche", () => {
  it("zeigt die Summe beider Familien, ohne sie aufzuschluesseln", () => {
    // Die Zeile "27 Vorlagen · 11 Sitzungsunterlagen" ist bewusst weg: die
    // Trefferliste gruppiert ohnehin nach Art, die Zweiteilung erklaerte nichts.
    expect(resultCounts(27, 11, true)).toEqual({
      zahl: "38",
      label: "Treffer",
    });
  });

  it("trennt Tausender", () => {
    expect(resultCounts(1200, 1300, true)).toEqual({
      zahl: "2.500",
      label: "Treffer",
    });
  });

  it("zeigt bei 0 Treffern eine schlichte Null", () => {
    expect(resultCounts(0, 0, true)).toEqual({
      zahl: "0",
      label: "Treffer",
    });
  });
});
