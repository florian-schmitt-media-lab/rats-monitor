import { describe, expect, it } from "vitest";
import { passend, vereinigeBoxen, zwischen } from "./karte-ansicht";

describe("passend", () => {
  it("passt einen breiten Ausschnitt in ein hohes Fenster, mittig, ohne zu verzerren", () => {
    // 200 × 100 Karteneinheiten in 400 × 400 px: Breite bestimmt den Maßstab (2 px je Einheit)
    expect(passend([0, 0, 200, 100], { breite: 400, hoehe: 400 })).toEqual([0, -50, 200, 200]);
  });

  it("gibt Rand in Prozent der Box dazu", () => {
    expect(passend([0, 0, 100, 100], { breite: 100, hoehe: 100 }, 0.1)).toEqual([-10, -10, 120, 120]);
  });

  it("hält Platz in Pixeln frei, etwa unten für die Legende", () => {
    // 100 × 100 in 100 × 150 px mit 50 px unten: innen 100 × 100, 1 px je Einheit
    expect(
      passend([0, 0, 100, 100], { breite: 100, hoehe: 150, rand: { oben: 0, rechts: 0, unten: 50, links: 0 } })
    ).toEqual([0, 0, 100, 150]);
  });

  it("übersteht ein Fenster ohne Maße", () => {
    const vb = passend([0, 0, 100, 50], { breite: 0, hoehe: 0 });
    expect(vb.every(Number.isFinite)).toBe(true);
  });
});

describe("vereinigeBoxen", () => {
  it("umschließt alle Boxen", () => {
    expect(vereinigeBoxen([[0, 5, 10, 10], [-3, 0, 4, 20]])).toEqual([-3, 0, 10, 20]);
  });
  it("ohne Boxen kein Ausschnitt", () => {
    expect(vereinigeBoxen([])).toBeNull();
  });
});

describe("zwischen", () => {
  it("läuft weich vom Start zum Ziel", () => {
    expect(zwischen([0, 0, 10, 10], [10, 10, 20, 20], 0)).toEqual([0, 0, 10, 10]);
    expect(zwischen([0, 0, 10, 10], [10, 10, 20, 20], 1)).toEqual([10, 10, 20, 20]);
    expect(zwischen([0, 0, 10, 10], [10, 10, 20, 20], 0.5)).toEqual([5, 5, 15, 15]);
  });
});
