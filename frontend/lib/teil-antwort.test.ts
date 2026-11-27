import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { groessenBefund, TEIL_WARNGRENZE_BYTES, VERCEL_GRENZE_BYTES } from "./teil-antwort-grenze";

/**
 * Vercel weist eine vorgerenderte Antwort ueber 19,07 MiB (20.000.000 Byte)
 * beim Deploy ab — und zwar erst NACH einem gruenen Build. Die Wache meldet
 * sich vorher, sobald ein Teil die Warngrenze reisst.
 */
describe("groessenBefund", () => {
  it("bleibt unter der Warngrenze still", () => {
    expect(groessenBefund(TEIL_WARNGRENZE_BYTES - 1).zuGross).toBe(false);
  });

  it("meldet ab der Warngrenze", () => {
    const b = groessenBefund(TEIL_WARNGRENZE_BYTES);
    expect(b.zuGross).toBe(true);
    expect(b.anteilVonGrenze).toBeCloseTo(TEIL_WARNGRENZE_BYTES / VERCEL_GRENZE_BYTES, 5);
  });

  it("liegt deutlich unter der Vercel-Grenze", () => {
    expect(TEIL_WARNGRENZE_BYTES).toBeLessThan(VERCEL_GRENZE_BYTES * 0.7);
  });
});

// Kopplungs-Test: beide zerlegten Endpunkte (je Gebiet und Teil) muessen
// statisch vorgerendert werden, nur ihre festen Teile kennen und durch die
// Groessenwache laufen.
// Faellt eines davon weg, merkt man es erst an einem gescheiterten Deploy.
describe("zerlegte Explorer-Endpunkte", () => {
  for (const route of ["explorer-aktuell", "explorer-archiv"]) {
    it(`${route} ist statisch, geschlossen und bewacht`, () => {
      const src = readFileSync(
        join(__dirname, "..", "app", "api", route, "[gebiet]", "[teil]", "route.ts"),
        "utf8",
      );
      expect(src).toMatch(/export const dynamic = "force-static"/);
      expect(src).toMatch(/export const dynamicParams = false/);
      expect(src).toMatch(/export const revalidate = 300/);
      expect(src).toMatch(/antwortMitGroessenwache\(/);
      // Eine zurueckgegebene 500 cachte Next als Teil (ISR); geworfen bleibt
      // der letzte gute Stand stehen.
      expect(src).toMatch(/throw err;/);
    });
  }
});
