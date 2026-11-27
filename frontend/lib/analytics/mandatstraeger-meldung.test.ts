import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const gemeldet: { name: string; detail?: Record<string, unknown> }[] = [];
vi.mock("./tracker", () => ({
  trackFeature: (name: string, detail?: Record<string, unknown>) => gemeldet.push({ name, detail }),
}));

import { mandFilterDetail, meldeMandFilter, meldeMandAnsicht, SUCHE_RUHE_MS } from "./mandatstraeger-meldung";
import { FEATURE_REGISTRY } from "./registry";

describe("mandFilterDetail", () => {
  it("macht aus dem Anlass der Filterleiste Filterart, Aktion und Weg", () => {
    expect(mandFilterDetail("fraktion")).toEqual({ filter: "fraktion", aktion: "setzen", weg: "leiste" });
    expect(mandFilterDetail("ganzes-gebiet")).toEqual({ filter: "kommune", aktion: "setzen", weg: "leiste" });
    expect(mandFilterDetail("amt-zurueck")).toEqual({ filter: "amt", aktion: "zuruecksetzen", weg: "leiste" });
    expect(mandFilterDetail("zuruecksetzen")).toEqual({ filter: "alle", aktion: "zuruecksetzen", weg: "leiste" });
  });

  it("unterscheidet die Wege von der Startseite und aus der Erkennung", () => {
    expect(mandFilterDetail("erkannt-kommune")).toEqual({ filter: "kommune", aktion: "setzen", weg: "erkannt" });
    expect(mandFilterDetail("rat")).toEqual({ filter: "gremium", aktion: "setzen", weg: "rat" });
    expect(mandFilterDetail("ansicht")).toEqual({ filter: "ansicht", aktion: "setzen", weg: "ansicht" });
    expect(mandFilterDetail("vorschlag")).toEqual({ filter: "ansicht", aktion: "setzen", weg: "vorschlag" });
  });

  it("zählt einen unbekannten Anlass als solchen, statt ihn zu verschlucken", () => {
    expect(mandFilterDetail("neu-erfunden")).toEqual({ filter: "unbekannt", aktion: "setzen", weg: "leiste" });
  });
});

describe("meldeMandFilter", () => {
  beforeEach(() => {
    gemeldet.length = 0;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("meldet einen Filterklick sofort", () => {
    meldeMandFilter("status");
    expect(gemeldet).toEqual([
      { name: "mandatstraeger_filter", detail: { filter: "status", aktion: "setzen", weg: "leiste" } },
    ]);
  });

  it("meldet das Tippen in der Suche einmal, nach einer Pause, ohne den Text", () => {
    for (let i = 0; i < 6; i++) {
      meldeMandFilter("suche");
      vi.advanceTimersByTime(300);
    }
    expect(gemeldet).toEqual([]);
    vi.advanceTimersByTime(SUCHE_RUHE_MS);
    expect(gemeldet).toEqual([
      { name: "mandatstraeger_filter", detail: { filter: "suche", aktion: "setzen", weg: "leiste" } },
    ]);
  });
});

describe("meldeMandAnsicht", () => {
  beforeEach(() => {
    gemeldet.length = 0;
  });

  it("trennt Speichern und Entfernen in zwei Ereignisse, weil nur Speichern Arbeit ist", () => {
    meldeMandAnsicht("speichern");
    meldeMandAnsicht("entfernen");
    meldeMandAnsicht("etwas anderes");
    expect(gemeldet.map((g) => g.name)).toEqual([
      "mandatstraeger_ansicht_gespeichert",
      "mandatstraeger_ansicht_entfernt",
    ]);
    expect(FEATURE_REGISTRY.mandatstraeger_ansicht_gespeichert?.arbeit).toBe(true);
    expect(FEATURE_REGISTRY.mandatstraeger_ansicht_entfernt?.arbeit).toBe(false);
  });
});
