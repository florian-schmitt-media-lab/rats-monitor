import { describe, it, expect } from "vitest";
import {
  TEXTGROESSE_OPTIONS,
  istTextgroesse,
  parseTextgroesse,
  textgroesseToAttr,
} from "./textgroesse";

describe("Textgröße-Stufen", () => {
  it("bietet vier Stufen von klein nach groß an", () => {
    expect(TEXTGROESSE_OPTIONS.map((o) => o.label)).toEqual([
      "Klein",
      "Mittel",
      "Groß",
      "Sehr groß",
    ]);
  });

  it("erkennt nur die vier bekannten Werte", () => {
    for (const o of TEXTGROESSE_OPTIONS) expect(istTextgroesse(o.value)).toBe(true);
    for (const muell of ["GROSS", "riesig", "", null, undefined, 7, {}]) {
      expect(istTextgroesse(muell), String(muell)).toBe(false);
    }
  });

  it("fällt bei fehlendem oder ungültigem Wert auf Mittel zurück", () => {
    expect(parseTextgroesse("gross")).toBe("gross");
    expect(parseTextgroesse(null)).toBe("normal");
    expect(parseTextgroesse("SEHR-GROSS")).toBe("normal");
  });

  it("setzt für Mittel kein Attribut, damit der Basis-Zoom aus dem CSS gilt", () => {
    expect(textgroesseToAttr("normal")).toBeNull();
    expect(textgroesseToAttr("kleiner")).toBe("kleiner");
    expect(textgroesseToAttr("sehr-gross")).toBe("sehr-gross");
  });
});
