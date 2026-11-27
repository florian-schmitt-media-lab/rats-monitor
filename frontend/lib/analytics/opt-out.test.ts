import { describe, expect, it } from "vitest";
import { resolveOptOut, isOptedOut, OPT_OUT_STORAGE_KEY } from "./opt-out";

describe("OPT_OUT_STORAGE_KEY", () => {
  it("verwendet den bestehenden Vercel-Analytics-Schlüssel", () => {
    expect(OPT_OUT_STORAGE_KEY).toBe("vercel-analytics-opt-out");
  });
});

describe("resolveOptOut", () => {
  it("?no-track schaltet ab und persistiert (set)", () => {
    expect(resolveOptOut("?no-track", null)).toEqual({ optedOut: true, persist: "set" });
  });

  it("?track schaltet ein und löscht die Persistenz (clear)", () => {
    expect(resolveOptOut("?track", "1")).toEqual({ optedOut: false, persist: "clear" });
  });

  it("ohne Param folgt dem gespeicherten Wert, ohne zu persistieren", () => {
    expect(resolveOptOut("", "1")).toEqual({ optedOut: true, persist: null });
    expect(resolveOptOut("", null)).toEqual({ optedOut: false, persist: null });
    expect(resolveOptOut("?foo=bar", "0")).toEqual({ optedOut: false, persist: null });
  });
});

describe("isOptedOut", () => {
  it("ist serverseitig (window undefined) sicher als opted-out", () => {
    expect(isOptedOut()).toBe(true);
  });
});
