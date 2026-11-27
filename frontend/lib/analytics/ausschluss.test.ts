import { describe, it, expect } from "vitest";
import {
  istAusgeschlossen,
  istTestkonto,
  ausschlussListe,
  ausgeschlossenePseudonyme,
  TESTKONTEN,
} from "./ausschluss";

const LISTE = "Chef@Example.org , admin@example.org";

describe("Ausschlussliste", () => {
  it("vergleicht normiert — Grossschreibung und Leerzeichen zählen nicht", () => {
    expect(istAusgeschlossen("admin@example.org", LISTE)).toBe(true);
    expect(istAusgeschlossen("  chef@example.ORG ", LISTE)).toBe(true);
  });

  it("lässt alle anderen durch", () => {
    expect(istAusgeschlossen("a.muster@redaktion.example", LISTE)).toBe(false);
    expect(istAusgeschlossen("", LISTE)).toBe(false);
    expect(istAusgeschlossen(null, LISTE)).toBe(false);
  });

  it("enthält ohne gesetzte Liste nur die Test-Konten — im Zweifel wird gezählt", () => {
    expect([...ausschlussListe("")]).toEqual([...TESTKONTEN]);
    expect(istAusgeschlossen("wer@auch.immer", "")).toBe(false);
  });
});

describe("Test-Konten der Browser-Abnahme", () => {
  // `scripts/abnahme-cookie.mjs` stellt nur `abnahme-…@`-Adressen aus. Das ist
  // Claude beim Prüfen im Browser, keine Redakteurin: am 2026-09-23 stand das
  // Konto als aktive Nutzerin in der Statistik.
  it("sind immer ausgeschlossen, auch ohne Eintrag in der Liste", () => {
    expect(istAusgeschlossen("abnahme-claude@redaktion.example", "")).toBe(true);
    expect(istAusgeschlossen("Abnahme-X@redaktion.example", "")).toBe(true);
  });
  it("erkennt nur das Muster am Anfang der Adresse", () => {
    expect(istTestkonto("abnahme-claude@redaktion.example")).toBe(true);
    expect(istTestkonto("abnahme@redaktion.example")).toBe(false);
    expect(istTestkonto("s.abnahme-x@redaktion.example")).toBe(false);
    expect(istTestkonto(null)).toBe(false);
  });
  it("stehen doppelt nur einmal in der Liste", () => {
    expect(ausschlussListe("abnahme-claude@redaktion.example, a@b.de").size).toBe(TESTKONTEN.length + 1);
  });
});

describe("ausgeschlossenePseudonyme", () => {
  // Golden-Wert aus `kennung.test.ts`: derselbe Secret, dieselbe Adresse.
  const SECRET = "testgeheimnis-0123456789abcdef";

  it("rechnet die Adressen in Pseudonyme um, die Test-Konten eingeschlossen", () => {
    const menge = ausgeschlossenePseudonyme(" A.Muster@redaktion.example ", SECRET);
    expect(menge.has("0cc7e39bd5398a93")).toBe(true);
    expect(menge.size).toBe(1 + TESTKONTEN.length);
  });

  it("ist ohne Secret leer — ohne Secret gibt es kein Pseudonym zu vergleichen", () => {
    expect(ausgeschlossenePseudonyme("a.muster@redaktion.example", "").size).toBe(0);
  });

  it("enthält ohne Liste nur die Test-Konten", () => {
    expect(ausgeschlossenePseudonyme("", SECRET).size).toBe(TESTKONTEN.length);
  });
});
