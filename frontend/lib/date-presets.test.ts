import { describe, it, expect } from "vitest";
import {
  RANGE_PRESETS,
  monateZurAuswahl,
  presetFrom,
  inDateRange,
  activePreset,
  monatGesperrt,
} from "./date-presets";

// Fester Referenztag, damit die Tests deterministisch sind (unabhaengig von der
// echten Systemuhr). presetFrom rechnet "heute minus Offset" lokal.
const heute = new Date(2026, 6, 3); // 2026-07-03 (Monat ist 0-basiert)

function byKey(key: string) {
  const p = RANGE_PRESETS.find((r) => r.key === key);
  if (!p) throw new Error(`Preset ${key} fehlt`);
  return p;
}

describe("presetFrom", () => {
  it("liefert fuer 30 Tage das Datum 30 Kalendertage vor heute (tagesgenau)", () => {
    expect(presetFrom(byKey("30d"), heute)).toBe("2026-06-03");
  });

  it("rechnet 12 Monate ueber die Jahresgrenze zurueck", () => {
    expect(presetFrom(byKey("12m"), heute)).toBe("2025-07-03");
  });

  it("rechnet 3 Monate zurueck (gleiches Jahr)", () => {
    expect(presetFrom(byKey("3m"), heute)).toBe("2026-04-03");
  });

  it("rechnet 3 Jahre zurueck", () => {
    expect(presetFrom(byKey("3y"), heute)).toBe("2023-07-03");
  });

  it("nullt Monat und Tag zweistellig aus (Padding)", () => {
    // 2026-01-05 minus 30 Tage -> 2025-12-06: prueft fuehrende Nullen.
    const jan = new Date(2026, 0, 5);
    expect(presetFrom(byKey("30d"), jan)).toBe("2025-12-06");
  });
});

describe("inDateRange", () => {
  it("filtert tagesgenau innerhalb desselben Monats (Kern der Pillen)", () => {
    // untere Grenze mitten im Monat: fruehere Tage desselben Monats fallen raus.
    expect(inDateRange("2026-06-05", "2026-06-10", "")).toBe(false);
    expect(inDateRange("2026-06-20", "2026-06-10", "")).toBe(true);
    expect(inDateRange("2026-06-10", "2026-06-10", "")).toBe(true); // inklusive
  });

  it("behandelt eine Monats-Untergrenze als Monatsanfang", () => {
    expect(inDateRange("2026-06-01", "2026-06", "")).toBe(true);
    expect(inDateRange("2026-06-30", "2026-06", "")).toBe(true);
    expect(inDateRange("2026-05-31", "2026-06", "")).toBe(false);
  });

  it("schliesst bei der Monats-Obergrenze den ganzen Monat ein", () => {
    expect(inDateRange("2026-06-30", "", "2026-06")).toBe(true);
    expect(inDateRange("2026-07-01", "", "2026-06")).toBe(false);
  });

  it("filtert bei tagesgenauer Obergrenze auf den Tag genau (Kalender-Bis)", () => {
    // spaetere Tage desselben Monats fallen raus, der Grenztag ist inklusive.
    expect(inDateRange("2026-06-20", "", "2026-06-15")).toBe(false);
    expect(inDateRange("2026-06-15", "", "2026-06-15")).toBe(true);
    expect(inDateRange("2026-06-10", "", "2026-06-15")).toBe(true);
  });

  it("kombiniert tagesgenaue Unter- und Obergrenze (Kalender-Range)", () => {
    expect(inDateRange("2026-06-15", "2026-06-10", "2026-06-20")).toBe(true);
    expect(inDateRange("2026-06-10", "2026-06-10", "2026-06-20")).toBe(true); // inkl. Start
    expect(inDateRange("2026-06-20", "2026-06-10", "2026-06-20")).toBe(true); // inkl. Ende
    expect(inDateRange("2026-06-21", "2026-06-10", "2026-06-20")).toBe(false);
    expect(inDateRange("2026-06-09", "2026-06-10", "2026-06-20")).toBe(false);
  });

  it("laesst ohne Grenzen alles durch", () => {
    expect(inDateRange("2026-06-15", "", "")).toBe(true);
    expect(inDateRange(null, "", "")).toBe(true);
  });

  it("wirft ein fehlendes Freigabedatum bei gesetzter Untergrenze raus", () => {
    expect(inDateRange(null, "2026-06", "")).toBe(false);
    expect(inDateRange("", "2026-01-01", "")).toBe(false);
  });
});

describe("activePreset", () => {
  it("markiert bei leerem Zeitraum die 'Alle'-Pille", () => {
    expect(activePreset("", "", heute)).toBe("all");
  });

  it("markiert die Pille, deren Untergrenze exakt passt", () => {
    expect(activePreset(presetFrom(byKey("12m"), heute), "", heute)).toBe("12m");
    expect(activePreset(presetFrom(byKey("30d"), heute), "", heute)).toBe("30d");
  });

  it("markiert keine Pille bei manuell gewaehltem Monat", () => {
    expect(activePreset("2026-03", "", heute)).toBeNull();
  });

  it("markiert keine Pille, sobald eine Obergrenze gesetzt ist", () => {
    // Presets lassen die Obergrenze offen ("bis heute"); mit gesetztem mto
    // passt keine Pille — auch 'Alle' nicht.
    expect(activePreset("", "2026-05", heute)).toBeNull();
    expect(activePreset(presetFrom(byKey("12m"), heute), "2026-05", heute)).toBeNull();
  });
});

describe("monatGesperrt", () => {
  it("sperrt im Von-Feld jeden Monat nach der Obergrenze", () => {
    expect(monatGesperrt("2022-05", "von", "", "2021-06")).toBe(true);
    expect(monatGesperrt("2021-06", "von", "", "2021-06")).toBe(false);
    expect(monatGesperrt("2021-01", "von", "", "2021-06")).toBe(false);
  });

  it("sperrt im Bis-Feld jeden Monat vor der Untergrenze", () => {
    expect(monatGesperrt("2021-06", "bis", "2022-05", "")).toBe(true);
    expect(monatGesperrt("2022-05", "bis", "2022-05", "")).toBe(false);
    expect(monatGesperrt("2023-01", "bis", "2022-05", "")).toBe(false);
  });

  it("vergleicht tagesgenaue Grenzen aus Pille oder Kalender auf Monatsebene", () => {
    expect(monatGesperrt("2022-05", "bis", "2022-05-20", "")).toBe(false);
    expect(monatGesperrt("2022-04", "bis", "2022-05-20", "")).toBe(true);
    expect(monatGesperrt("2022-05", "von", "", "2022-05-03")).toBe(false);
    expect(monatGesperrt("2022-06", "von", "", "2022-05-03")).toBe(true);
  });

  it("sperrt nichts, solange die Gegengrenze offen ist", () => {
    expect(monatGesperrt("2030-01", "von", "", "")).toBe(false);
    expect(monatGesperrt("2000-01", "bis", "", "")).toBe(false);
  });
});

describe("monateZurAuswahl", () => {
  it("führt den Monat einer gesetzten Grenze, auch wenn es dort keine Vorlagen gibt", () => {
    // Sonst zeigt das Von-Feld bei „letzte 3 Jahre“ „ab Beginn“, obwohl eine Grenze gilt.
    expect(monateZurAuswahl(["2025-10", "2026-01"], "2023-09-25", "")).toEqual([
      "2023-09",
      "2025-10",
      "2026-01",
    ]);
  });
});
