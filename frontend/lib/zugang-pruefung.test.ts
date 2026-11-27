import { describe, expect, it, vi } from "vitest";
import { istZugangAdmin, pruefeZugang } from "./zugang-pruefung";
import { LEER, fuegeHinzu } from "./zugang-freigaben";

const RULES = { domains: ["redaktion.example"], emails: ["admin@example.org"] };
const freigaben = fuegeHinzu(LEER, {
  art: "domain", wert: "kreisblatt.example", durch: "f", jetzt: new Date().toISOString(),
}).freigaben;

describe("pruefeZugang", () => {
  it("lässt Regel-Adressen herein, ohne den Bucket zu fragen", async () => {
    const ladeFreigaben = vi.fn();
    expect(await pruefeZugang("a@redaktion.example", { rules: RULES, ladeFreigaben, melden: vi.fn() }))
      .toEqual({ erlaubt: true, frei: false });
    expect(ladeFreigaben).not.toHaveBeenCalled();
  });

  it("lässt eine per Mail freigeschaltete Domain herein und stempelt sie", async () => {
    expect(await pruefeZugang("a@kreisblatt.example", {
      rules: RULES, ladeFreigaben: async () => freigaben, melden: vi.fn(),
    })).toEqual({ erlaubt: true, frei: true });
  });

  it("weist eine unbekannte Domain ab und nennt sie", async () => {
    expect(await pruefeZugang("A@Anders.example", {
      rules: RULES, ladeFreigaben: async () => freigaben, melden: vi.fn(),
    })).toEqual({ erlaubt: false, domain: "anders.example" });
  });

  it("meldet einen Bucket-Ausfall und weist ab, statt zu werfen", async () => {
    const melden = vi.fn();
    const r = await pruefeZugang("a@kreisblatt.example", {
      rules: RULES, ladeFreigaben: async () => { throw new Error("gcs down"); }, melden,
    });
    expect(r).toEqual({ erlaubt: false, domain: "kreisblatt.example" });
    expect(melden).toHaveBeenCalledOnce();
  });
});

describe("istZugangAdmin", () => {
  it("liest die Admins aus der Env, ohne Env ist niemand Admin", () => {
    expect(istZugangAdmin(" Admin@example.org ", undefined)).toBe(false);
    expect(istZugangAdmin(" Admin@example.org ", "admin@example.org")).toBe(true);
    expect(istZugangAdmin("x@redaktion.example", undefined)).toBe(false);
    expect(istZugangAdmin("x@redaktion.example", "y@redaktion.example, X@redaktion.example")).toBe(true);
  });
});
