import { describe, it, expect } from "vitest";
import { pagesToRender, placeholderHeights } from "./pdf-lazy";

describe("placeholderHeights", () => {
  it("skaliert jede Seite auf die verfuegbare CSS-Breite (Seitenverhaeltnis bleibt)", () => {
    expect(
      placeholderHeights([{ width: 600, height: 800 }], 300)
    ).toEqual([{ width: 300, height: 400 }]);
  });

  it("skaliert auch hoch, wenn die CSS-Breite groesser als die Seite ist", () => {
    expect(placeholderHeights([{ width: 595, height: 842 }], 1190)).toEqual([
      { width: 1190, height: 1684 },
    ]);
  });

  it("behandelt Querformat-Seiten korrekt (breiter als hoch)", () => {
    expect(placeholderHeights([{ width: 842, height: 595 }], 842)).toEqual([
      { width: 842, height: 595 },
    ]);
  });

  it("mischt Hoch- und Querformat im selben Dokument seitenweise", () => {
    expect(
      placeholderHeights(
        [
          { width: 600, height: 800 },
          { width: 800, height: 600 },
        ],
        400
      )
    ).toEqual([
      { width: 400, height: 533.3333333333334 },
      { width: 400, height: 300 },
    ]);
  });

  it("liefert fuer ein leeres Dokument eine leere Liste", () => {
    expect(placeholderHeights([], 800)).toEqual([]);
  });

  it("faellt bei unbrauchbarer Breite auf ein quadratisches Fallback-Mass zurueck", () => {
    // Vor dem ersten Layout kann die gemessene Breite 0 sein — dann darf
    // keine Hoehe NaN/Infinity werden, sonst kollabiert die Scrollhoehe.
    expect(placeholderHeights([{ width: 0, height: 800 }], 300)).toEqual([
      { width: 300, height: 300 },
    ]);
    expect(placeholderHeights([{ width: 600, height: 800 }], 0)).toEqual([
      { width: 0, height: 0 },
    ]);
  });
});

describe("pagesToRender", () => {
  it("rendert in der Mitte die sichtbare Seite plus Vorlauf in beide Richtungen", () => {
    expect(pagesToRender(5, 20, 2)).toEqual([3, 4, 5, 6, 7]);
  });

  it("klemmt am Dokumentanfang, statt negative Indizes zu liefern", () => {
    expect(pagesToRender(0, 20, 2)).toEqual([0, 1, 2]);
    expect(pagesToRender(1, 20, 2)).toEqual([0, 1, 2, 3]);
  });

  it("klemmt am Dokumentende auf die letzte Seite", () => {
    expect(pagesToRender(19, 20, 2)).toEqual([17, 18, 19]);
  });

  it("rendert mit margin 0 nur die sichtbare Seite", () => {
    expect(pagesToRender(7, 20, 0)).toEqual([7]);
  });

  it("kommt mit einem einseitigen Dokument klar", () => {
    expect(pagesToRender(0, 1, 3)).toEqual([0]);
  });

  it("liefert fuer ein leeres Dokument nichts", () => {
    expect(pagesToRender(0, 0, 3)).toEqual([]);
  });

  it("liefert nichts, wenn die sichtbare Seite ausserhalb des Dokuments liegt", () => {
    // Kann beim Dokumentwechsel kurz auftreten (alter Index, neues PDF).
    expect(pagesToRender(50, 5, 1)).toEqual([]);
    expect(pagesToRender(-10, 5, 1)).toEqual([]);
  });

  it("liefert die Indizes sortiert und ohne Dubletten", () => {
    const seiten = pagesToRender(4, 10, 3);
    expect(seiten).toEqual([...seiten].sort((a, b) => a - b));
    expect(new Set(seiten).size).toBe(seiten.length);
  });
});
