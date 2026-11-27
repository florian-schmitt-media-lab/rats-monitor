import { describe, it, expect } from "vitest";
import { erstmals, ERSTMALS_FENSTER_MS } from "./erstmals";

describe("erstmals", () => {
  it("lässt dasselbe Ziel nach einem Umweg (Remount) nicht noch einmal zählen", () => {
    expect(erstmals("rat", "musterstadt:1", 0)).toBe(true);
    expect(erstmals("rat", "musterstadt:1", 60_000)).toBe(false);
  });

  it("zählt ein anderes Ziel und danach das erste wieder", () => {
    expect(erstmals("rat2", "a", 0)).toBe(true);
    expect(erstmals("rat2", "b", 1_000)).toBe(true);
    expect(erstmals("rat2", "a", 2_000)).toBe(true);
  });

  it("zählt dasselbe Ziel nach Ablauf des Fensters wieder", () => {
    expect(erstmals("rat3", "a", 0)).toBe(true);
    expect(erstmals("rat3", "a", ERSTMALS_FENSTER_MS + 1)).toBe(true);
  });

  it("trennt die Kanäle", () => {
    expect(erstmals("person", "x", 0)).toBe(true);
    expect(erstmals("rat4", "x", 0)).toBe(true);
  });
});
