import { describe, expect, it } from "vitest";
import { safeNextPath } from "./safe-next-path";

describe("safeNextPath", () => {
  it("lässt gegatete Pfade durch", () => {
    expect(safeNextPath("/statistik")).toBe("/statistik");
    expect(safeNextPath("/feedback")).toBe("/feedback");
  });

  it("erlaubt Subpfade und erhält Query-Strings der Allowlist-Pfade", () => {
    expect(safeNextPath("/statistik?range=7")).toBe("/statistik?range=7");
    expect(safeNextPath("/feedback/abc")).toBe("/feedback/abc");
  });

  it("fällt bei fehlendem/leerem next auf /feedback zurück", () => {
    expect(safeNextPath(null)).toBe("/feedback");
    expect(safeNextPath(undefined)).toBe("/feedback");
    expect(safeNextPath("")).toBe("/feedback");
  });

  it("blockt Open Redirects und fremde Pfade", () => {
    expect(safeNextPath("https://evil.com")).toBe("/feedback");
    expect(safeNextPath("//evil.com")).toBe("/feedback");
    expect(safeNextPath("/../etc")).toBe("/feedback");
    expect(safeNextPath("/feedback/../../evil")).toBe("/feedback");
    expect(safeNextPath("/pdf")).toBe("/feedback");
    expect(safeNextPath("/")).toBe("/feedback");
    expect(safeNextPath("\\evil")).toBe("/feedback");
    expect(safeNextPath("/statistikattack")).toBe("/feedback");
  });
});
