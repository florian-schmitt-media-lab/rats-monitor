import { describe, expect, it } from "vitest";
import { dayKeyBerlin, berlinDayRange } from "./day-key";

describe("dayKeyBerlin", () => {
  it("gibt das Berliner Datum als YYYY-MM-DD zurück", () => {
    // 2026-07-15 10:00 UTC -> in Berlin (Sommerzeit, +2) noch der 15.
    expect(dayKeyBerlin(new Date("2026-07-15T10:00:00Z"))).toBe("2026-07-15");
  });

  it("rechnet kurz vor Mitternacht UTC auf den nächsten Berliner Tag um", () => {
    // 2026-07-15 23:30 UTC -> Berlin +2 -> 2026-07-16 01:30
    expect(dayKeyBerlin(new Date("2026-07-15T23:30:00Z"))).toBe("2026-07-16");
  });

  it("gilt auch über die Winterzeit-Grenze (+1)", () => {
    // 2026-01-15 23:30 UTC -> Berlin +1 -> 2026-01-16 00:30
    expect(dayKeyBerlin(new Date("2026-01-15T23:30:00Z"))).toBe("2026-01-16");
  });
});

describe("berlinDayRange", () => {
  it("gibt count aufsteigende Tage bis heute (Berlin)", () => {
    const days = berlinDayRange(new Date("2026-07-15T10:00:00Z"), 3);
    expect(days).toEqual(["2026-07-13", "2026-07-14", "2026-07-15"]);
  });

  it("überschreitet Monatsgrenzen korrekt", () => {
    const days = berlinDayRange(new Date("2026-08-01T10:00:00Z"), 2);
    expect(days).toEqual(["2026-07-31", "2026-08-01"]);
  });
});
