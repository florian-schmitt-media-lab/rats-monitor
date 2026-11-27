import { describe, expect, it } from "vitest";
import { createNutzerLimit } from "./nutzer-limit";

describe("createNutzerLimit", () => {
  it("lässt max Aufrufe je Nutzer durch und nennt danach die Wartezeit", () => {
    const limit = createNutzerLimit({ windowMs: 60_000, max: 2 });
    expect(limit.consume("a@redaktion.example", 0)).toEqual({ allowed: true });
    expect(limit.consume("a@redaktion.example", 1_000)).toEqual({ allowed: true });
    expect(limit.consume("a@redaktion.example", 10_000)).toEqual({ allowed: false, retryAfterSec: 50 });
    expect(limit.consume("b@redaktion.example", 10_000)).toEqual({ allowed: true });
  });

  it("gibt nach Ablauf des Fensters wieder frei", () => {
    const limit = createNutzerLimit({ windowMs: 60_000, max: 1 });
    limit.consume("a@redaktion.example", 0);
    expect(limit.consume("a@redaktion.example", 60_001)).toEqual({ allowed: true });
  });
});
