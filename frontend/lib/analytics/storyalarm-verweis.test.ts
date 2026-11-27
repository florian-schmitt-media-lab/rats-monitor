import { describe, it, expect, vi, beforeEach } from "vitest";

const gemeldet: { name: string; detail?: Record<string, unknown> }[] = [];
vi.mock("./tracker", () => ({
  trackFeature: (name: string, detail?: Record<string, unknown>) => gemeldet.push({ name, detail }),
}));

import { meldeStoryalarmFundGeoeffnet, merkeStoryalarmVerweis } from "./storyalarm-meldung";

beforeEach(() => {
  gemeldet.length = 0;
});

describe("Querverweis: der Klick merkt den Weg, das Öffnen der Fundseite meldet ihn", () => {
  it("meldet das Öffnen mit der Seite, von der der Hinweis kam, statt „verweis“", () => {
    merkeStoryalarmVerweis("person", "f-000000000001", 1_000);
    meldeStoryalarmFundGeoeffnet("verweis", "personen", "testlauf", { fundId: "f-000000000001", jetzt: 3_000 });
    expect(gemeldet).toEqual([
      { name: "storyalarm_fund_geoeffnet", detail: { weg: "person", kategorie: "personen", herkunft: "testlauf" } },
    ]);
  });

  it("meldet einen Klick nur einmal: das nächste Öffnen fällt auf den eigenen Weg zurück", () => {
    merkeStoryalarmVerweis("heute", "f-000000000001", 1_000);
    meldeStoryalarmFundGeoeffnet("verweis", "geld", "nachtlauf", { jetzt: 2_000 });
    meldeStoryalarmFundGeoeffnet("liste", "geld", "nachtlauf", { jetzt: 2_500 });
    expect(gemeldet.map((g) => g.detail?.weg)).toEqual(["heute", "liste"]);
  });

  it("vergisst einen alten Klick oder einen Klick auf einen anderen Fund", () => {
    merkeStoryalarmVerweis("vorlage", "f-000000000001", 1_000);
    meldeStoryalarmFundGeoeffnet("direkt", "geld", "nachtlauf", { jetzt: 1_000 + 60_000 });
    merkeStoryalarmVerweis("sitzung", "f-000000000001", 100_000);
    meldeStoryalarmFundGeoeffnet("liste", "geld", "nachtlauf", { fundId: "f-000000000002", jetzt: 100_500 });
    expect(gemeldet.map((g) => g.detail?.weg)).toEqual(["direkt", "liste"]);
  });
});
