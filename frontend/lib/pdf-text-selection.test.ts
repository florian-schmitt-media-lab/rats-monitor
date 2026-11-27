import { describe, it, expect } from "vitest";
import { classifySoftBreaks } from "./pdf-text-selection";

// Reine Umbruch-Klassifizierung des Copy-Reflows (die DOM-/Selection-Teile des
// Moduls sind Integrationsglue und werden im Browser verifiziert). Zahlen sind an
// echter Geometrie (Bersenbruecker Einzelhandelskonzept) angelehnt.
describe("classifySoftBreaks", () => {
  it("weich, wenn das erste Wort der Folgezeile nicht mehr in die Luecke passte", () => {
    // maxRight = 1000. Umbruch i nutzt rights[i] + firstWordWidths[i+1]:
    //   0: gap=10,  w=75  -> weich
    //   1: gap=0,   w=95  -> weich
    //   2: gap=170, w=60  -> hart  (naechstes Wort haette gepasst = Absatzende)
    //   3: gap=85,  w=135 -> weich
    const rights = [990, 1000, 830, 915, 750];
    const firstWordWidths = [60, 75, 95, 60, 135];
    expect(classifySoftBreaks(rights, firstWordWidths)).toEqual([
      true,
      true,
      false,
      true,
    ]);
  });

  it("liefert [] bei nur einer Zeile (kein Umbruch)", () => {
    expect(classifySoftBreaks([900], [50])).toEqual([]);
  });

  it("leere Zeilen (nicht-endliche Rechtskante / fehlendes Wort) sind nie weich", () => {
    // 0: Folgezeile leer (w=null) -> hart; 1: aktuelle Zeile leer (-Infinity) -> hart
    expect(
      classifySoftBreaks([900, -Infinity, 900], [40, null, 40])
    ).toEqual([false, false]);
  });

  it("nicht ausgelegter Layer (alle Rechtskanten 0) -> nichts weich", () => {
    expect(classifySoftBreaks([0, 0, 0], [10, 10, 10])).toEqual([
      false,
      false,
    ]);
  });

  it("fehlende Wortbreite (null) -> konservativ hart", () => {
    expect(classifySoftBreaks([990, 800], [50, null])).toEqual([false]);
  });
});
