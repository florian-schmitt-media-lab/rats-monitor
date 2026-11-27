import { describe, it, expect } from "vitest";
import { shouldShowBackToTop } from "./back-to-top";

describe("shouldShowBackToTop", () => {
  it("bleibt verborgen, solange man nah am Seitenanfang ist", () => {
    expect(shouldShowBackToTop(0)).toBe(false);
    expect(shouldShowBackToTop(120)).toBe(false);
  });

  it("erscheint ab der Schwelle (inklusive Grenzwert)", () => {
    expect(shouldShowBackToTop(599)).toBe(false);
    expect(shouldShowBackToTop(600)).toBe(true);
    expect(shouldShowBackToTop(2000)).toBe(true);
  });

  it("respektiert eine eigene Schwelle", () => {
    expect(shouldShowBackToTop(150, 100)).toBe(true);
    expect(shouldShowBackToTop(80, 100)).toBe(false);
  });
});
