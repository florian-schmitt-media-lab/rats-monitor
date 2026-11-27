import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DETAILSEITEN } from "./detailseiten";
import { ERLAUBT_DYNAMISCH, ERWARTET_ISR } from "./routen-erwartung";

// Die Listen des Routen-Wächters verrotten nicht still: jeder Eintrag ist eine
// echte Route im app/-Baum, und keine Route steht in zwei Listen.
const APP = join(__dirname, "..", "app");
const gibtEs = (route: string) =>
  existsSync(join(APP, route, "page.tsx")) || existsSync(join(APP, route, "route.ts"));

describe("Routen-Erwartung", () => {
  it.each([...ERWARTET_ISR, ...Object.keys(ERLAUBT_DYNAMISCH)])("%s gibt es im app/-Baum", (route) => {
    expect(gibtEs(route)).toBe(true);
  });

  it("nennt die Detailseiten nicht doppelt (die kommen aus DETAILSEITEN)", () => {
    for (const r of DETAILSEITEN) expect(ERWARTET_ISR).not.toContain(r);
  });

  it("führt keine Route zugleich als ISR und als erlaubt dynamisch", () => {
    for (const r of ERWARTET_ISR) expect(ERLAUBT_DYNAMISCH).not.toHaveProperty(r);
  });

  it("begründet jede erlaubt dynamische Seite", () => {
    for (const grund of Object.values(ERLAUBT_DYNAMISCH)) expect(grund.trim().length).toBeGreaterThan(5);
  });
});
