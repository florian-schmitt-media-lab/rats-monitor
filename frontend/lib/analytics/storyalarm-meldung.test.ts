import { describe, it, expect, vi, beforeEach } from "vitest";

const gemeldet: { name: string; detail?: Record<string, unknown> }[] = [];
vi.mock("./tracker", () => ({
  trackFeature: (name: string, detail?: Record<string, unknown>) => gemeldet.push({ name, detail }),
}));

import {
  fundWeg,
  meldeStoryalarmAbo,
  meldeStoryalarmFilter,
  meldeStoryalarmFundGeoeffnet,
  meldeStoryalarmRueckmeldung,
} from "./storyalarm-meldung";
import { FEATURE_REGISTRY } from "./registry";

beforeEach(() => {
  gemeldet.length = 0;
});

describe("fundWeg", () => {
  it("erkennt Liste, Mail, Verweis und Direktaufruf", () => {
    expect(fundWeg({ referrer: "https://r.example/storyalarm?kat=geld", origin: "https://r.example", mail: false })).toBe("liste");
    expect(fundWeg({ referrer: "", origin: "https://r.example", mail: true })).toBe("mail");
    expect(fundWeg({ referrer: "https://r.example/vorlage/musterstadt/1", origin: "https://r.example", mail: false })).toBe("verweis");
    expect(fundWeg({ referrer: "https://anders.example/", origin: "https://r.example", mail: false })).toBe("direkt");
    expect(fundWeg({ referrer: "", origin: "https://r.example", mail: false })).toBe("direkt");
  });
});

describe("Melder", () => {
  it("meldet das Öffnen eines Funds nur mit Enums", () => {
    meldeStoryalarmFundGeoeffnet("liste", "geld", "testlauf");
    expect(gemeldet).toEqual([
      { name: "storyalarm_fund_geoeffnet", detail: { weg: "liste", kategorie: "geld", herkunft: "testlauf" } },
    ]);
  });

  it("meldet einen Filter mit Art und Aktion, den Wert nur als Schlüssel aus dem Katalog", () => {
    meldeStoryalarmFilter("kategorie", "geld");
    meldeStoryalarmFilter("zuruecksetzen");
    expect(gemeldet.map((g) => g.detail)).toEqual([
      { filter: "kategorie", aktion: "setzen", wert: "geld" },
      { filter: "alle", aktion: "zuruecksetzen" },
    ]);
  });

  it("meldet Rückmeldung und Abo mit den Feldern des Vertrags", () => {
    meldeStoryalarmRueckmeldung("kein_fund", "ansicht");
    meldeStoryalarmRueckmeldung(null, "ansicht");
    meldeStoryalarmAbo({ aktion: "angelegt", takt: "woche", nur_stark: true, gebiete_n: 2, mit_wunsch: true });
    expect(gemeldet).toEqual([
      { name: "storyalarm_rueckmeldung", detail: { urteil: "kein_fund", weg: "ansicht", aktion: "setzen" } },
      { name: "storyalarm_rueckmeldung", detail: { urteil: "keins", weg: "ansicht", aktion: "zuruecknehmen" } },
      {
        name: "storyalarm_abo",
        detail: { aktion: "angelegt", takt: "woche", nur_stark: true, gebiete_n: 2, mit_wunsch: true },
      },
    ]);
  });

  it("kennt jeden gemeldeten Namen in der Registry", () => {
    for (const n of [
      "storyalarm_fund_geoeffnet",
      "storyalarm_filter",
      "storyalarm_rueckmeldung",
      "storyalarm_gemerkt",
      "storyalarm_kopiert",
      "storyalarm_abo",
      "storyalarm_wunsch",
    ]) {
      expect(FEATURE_REGISTRY[n], n).toBeDefined();
    }
  });
});
