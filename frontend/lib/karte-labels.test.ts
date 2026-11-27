import { describe, expect, it } from "vitest";
import { platziereLabels } from "./karte-labels";

const W = { breite: 400, hoehe: 300 };

describe("platziereLabels", () => {
  it("zeigt nichts doppelt übereinander: der höhere Rang gewinnt", () => {
    const sichtbar = platziereLabels(
      [
        { schluessel: "klein", x: 100, y: 100, breite: 60, hoehe: 16, rang: 1 },
        { schluessel: "gross", x: 110, y: 104, breite: 60, hoehe: 16, rang: 5 },
        { schluessel: "fern", x: 300, y: 200, breite: 60, hoehe: 16, rang: 2 },
      ],
      W
    );
    expect([...sichtbar].sort()).toEqual(["fern", "gross"]);
  });

  it("ein erzwungenes Label (überfahren, Suchtreffer) steht immer, auch auf belegtem Platz", () => {
    const sichtbar = platziereLabels(
      [
        { schluessel: "a", x: 100, y: 100, breite: 60, hoehe: 16, rang: 9 },
        { schluessel: "b", x: 105, y: 100, breite: 60, hoehe: 16, rang: 1, immer: true },
      ],
      W
    );
    expect(sichtbar.has("b")).toBe(true);
  });

  it("lässt Labels außerhalb des Fensters weg", () => {
    const sichtbar = platziereLabels([{ schluessel: "a", x: -200, y: 50, breite: 40, hoehe: 16, rang: 1 }], W);
    expect(sichtbar.size).toBe(0);
  });

  it("weicht schon belegten Flächen aus (Punkte für kleine Gemeinden)", () => {
    const sichtbar = platziereLabels(
      [{ schluessel: "a", x: 100, y: 100, breite: 60, hoehe: 16, rang: 1 }],
      W,
      [[90, 90, 110, 110]]
    );
    expect(sichtbar.size).toBe(0);
  });
});
