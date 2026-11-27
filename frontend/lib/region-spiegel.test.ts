import { describe, expect, it } from "vitest";
import { REGION_STORAGE_KEY, ladeGebiet, leseGespiegelteRegion, spiegleRegion } from "./region-spiegel";

// Der Explorer laedt nur das Gebiet des Nutzers. Welches das ist, steht im
// Profil — und das kommt erst nach /api/auth/me und /api/preferences. Damit
// der Download nicht auf diesen Umweg wartet, spiegelt das Geraet das Gebiet
// und der Explorer startet damit.
function speicher(start: Record<string, string> = {}) {
  const m = new Map(Object.entries(start));
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
  };
}

describe("ladeGebiet", () => {
  it("nimmt das Profil, sobald es feststeht", () => {
    expect(ladeGebiet({ profilGeladen: true, region: "sh", gespiegelt: "osnabrueck" })).toBe("sh");
  });

  it("startet vorher mit dem gespiegelten Gebiet", () => {
    expect(ladeGebiet({ profilGeladen: false, region: "osnabrueck", gespiegelt: "sh" })).toBe("sh");
  });

  it("faellt ohne Spiegel auf die Vorbelegung der Schale zurueck", () => {
    expect(ladeGebiet({ profilGeladen: false, region: "osnabrueck", gespiegelt: null })).toBe(
      "osnabrueck",
    );
  });
});

describe("Spiegel im localStorage", () => {
  it("liest zurueck, was geschrieben wurde", () => {
    const s = speicher();
    spiegleRegion("friesland", s);
    expect(leseGespiegelteRegion(s)).toBe("friesland");
  });

  it("nimmt nur bekannte Gebiete an", () => {
    expect(leseGespiegelteRegion(speicher({ [REGION_STORAGE_KEY]: "atlantis" }))).toBeNull();
    expect(leseGespiegelteRegion(speicher())).toBeNull();
  });

  // Privatmodus: ein gesperrter Speicher heisst nur „kein Spiegel".
  it("uebersteht einen gesperrten Speicher", () => {
    const kaputt = {
      getItem: () => {
        throw new Error("gesperrt");
      },
      setItem: () => {
        throw new Error("gesperrt");
      },
    };
    expect(leseGespiegelteRegion(kaputt)).toBeNull();
    expect(() => spiegleRegion("sh", kaputt)).not.toThrow();
  });

  // Blockierte Site-Daten: dann wirft schon der Zugriff auf `localStorage`,
  // nicht erst getItem.
  it("uebersteht einen Speicher, dessen Zugriff schon wirft", () => {
    const vorher = Object.getOwnPropertyDescriptor(globalThis, "window");
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      value: Object.defineProperty({}, "localStorage", {
        get() {
          throw new Error("SecurityError");
        },
      }),
    });
    try {
      expect(leseGespiegelteRegion()).toBeNull();
      expect(() => spiegleRegion("sh")).not.toThrow();
    } finally {
      if (vorher) Object.defineProperty(globalThis, "window", vorher);
      else delete (globalThis as { window?: unknown }).window;
    }
  });
});
