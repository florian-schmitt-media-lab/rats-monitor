import { describe, expect, it } from "vitest";
import { cacheGueltig, parseGebietsDaten } from "./gebiet-daten";

describe("cacheGueltig", () => {
  const eintrag = { tag: "2026-08-11", ablauf: 1_000 };

  it("verwirft einen leeren Cache", () => {
    expect(cacheGueltig(null, "2026-08-11", 0)).toBe(false);
  });

  it("nimmt einen frischen Eintrag desselben Tages an", () => {
    expect(cacheGueltig(eintrag, "2026-08-11", 999)).toBe(true);
  });

  it("verwirft den Eintrag nach Ablauf der Frist", () => {
    expect(cacheGueltig(eintrag, "2026-08-11", 1_000)).toBe(false);
    expect(cacheGueltig(eintrag, "2026-08-11", 1_001)).toBe(false);
  });

  it("verwirft den Eintrag über Mitternacht, auch wenn die Frist noch läuft", () => {
    // Das 12-Monats-Fenster verschiebt sich mit dem Tag: ein Eintrag von gestern
    // zählte sonst noch mit.
    expect(cacheGueltig(eintrag, "2026-08-12", 999)).toBe(false);
  });
});

describe("parseGebietsDaten", () => {
  const w = (
    dokumente: number,
    letzte30: number,
    gremien: number,
    sitzungsdokumente = 0
  ) => ({ dokumente, letzte30, gremien, sitzungsdokumente });

  const gut = {
    kommunen: [
      { top: "Melle", mitglieder: [] },
      { top: "Samtgemeinde Lindental", mitglieder: ["Probehain", "Eichendorf"] },
    ],
    wirkung: {
      Melle: w(120, 4, 9, 31),
      "gemeinde:Probehain": w(12, 0, 2),
    },
    erfassung: { Melle: "2025-08" },
  };

  it("reicht eine gültige Antwort durch", () => {
    expect(parseGebietsDaten(gut)).toEqual(gut);
  });

  it("nimmt eine leere Antwort an", () => {
    expect(parseGebietsDaten({ kommunen: [], wirkung: {} })).toEqual({
      kommunen: [],
      wirkung: {},
      erfassung: {},
    });
  });

  it("weist an, was keine Gebiets-Daten sind", () => {
    expect(parseGebietsDaten(null)).toBeNull();
    expect(parseGebietsDaten("nein")).toBeNull();
    expect(parseGebietsDaten({})).toBeNull();
    expect(parseGebietsDaten({ kommunen: [], wirkung: null })).toBeNull();
    expect(parseGebietsDaten({ kommunen: {}, wirkung: {} })).toBeNull();
  });

  it("wirft unbrauchbare Kommunen-Einträge weg, statt sie durchzureichen", () => {
    // Ein Eintrag ohne `top` bräche die Auswahl-Liste still (leere Kachel).
    const roh = {
      kommunen: [{ top: "Melle", mitglieder: [] }, { mitglieder: [] }, 7],
      wirkung: {},
    };
    expect(parseGebietsDaten(roh)).toEqual({
      kommunen: [{ top: "Melle", mitglieder: [] }],
      wirkung: {},
      erfassung: {},
    });
  });

  it("ergänzt fehlende Mitglieder zur leeren Liste", () => {
    expect(parseGebietsDaten({ kommunen: [{ top: "Melle" }], wirkung: {} })).toEqual({
      kommunen: [{ top: "Melle", mitglieder: [] }],
      wirkung: {},
      erfassung: {},
    });
  });

  it("überspringt Wirkungs-Einträge mit unbrauchbaren Zahlen", () => {
    const roh = {
      kommunen: [],
      wirkung: {
        Melle: w(5, 1, 2),
        Kaputt: { dokumente: "viele", letzte30: 1, gremien: 2 },
        Leer: null,
      },
    };
    expect(parseGebietsDaten(roh)).toEqual({
      kommunen: [],
      wirkung: { Melle: w(5, 1, 2) },
      erfassung: {},
    });
  });

  it("verwirft einen Wirkungs-Eintrag NICHT, nur weil die Sitzungsdokumente fehlen", () => {
    // Eine Antwort aus dem Cache einer älteren Auslieferung kennt das Feld
    // nicht. Sie ganz zu verwerfen leerte die Spalte „Was das bewirkt"
    // komplett; ohne das Feld entfällt still nur die Zusatzzeile.
    const roh = {
      kommunen: [],
      wirkung: { Melle: { dokumente: 5, letzte30: 1, gremien: 2 } },
    };
    expect(parseGebietsDaten(roh)?.wirkung.Melle).toEqual(w(5, 1, 2, 0));
  });

  it("nimmt vom Erfassungsstand nur echte Monate an", () => {
    const roh = {
      kommunen: [],
      wirkung: {},
      erfassung: { Melle: "2025-08", Kaputt: "irgendwann", Zahl: 2025 },
    };
    expect(parseGebietsDaten(roh)?.erfassung).toEqual({ Melle: "2025-08" });
  });
});
