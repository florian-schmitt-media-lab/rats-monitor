import { describe, it, expect } from "vitest";
import { cityColor, CITY_COLORS } from "./city-colors";

describe("cityColor", () => {
  it("gibt die hinterlegte Farbe einer bekannten Kommune", () => {
    expect(cityColor("Melle")).toBe(CITY_COLORS["Melle"]);
  });

  it("unterscheidet Stadt und Samtgemeinde Bersenbrück", () => {
    // Beide erscheinen als eigener Chip (stadtFacet) und dürfen sich nicht
    // dieselbe Farbe teilen.
    expect(cityColor("Stadt Bersenbrück")).not.toBe(cityColor("Samtgemeinde Bersenbrück"));
  });

  it("fällt bei unbekannter Kommune auf den neutralen Ton zurück", () => {
    expect(cityColor("Beispielhausen")).toBe("#8a8175");
    expect(cityColor("")).toBe("#8a8175");
  });
});
