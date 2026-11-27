import { describe, it, expect } from "vitest";
import { gebietsFrageOptionen, zeigeGebietsFrage } from "./gebiets-frage";

const basis = {
  angemeldet: true,
  regionGewaehlt: false,
  erfassteGebiete: ["osnabrueck", "sh"] as const,
  weggeklickt: false,
  profilGeladen: true,
};

describe("zeigeGebietsFrage", () => {
  it("fragt einen Bestandsnutzer genau einmal", () => {
    expect(zeigeGebietsFrage(basis)).toBe(true);
  });

  it("fragt nie wieder, sobald ein Gebiet gewählt ist", () => {
    expect(zeigeGebietsFrage({ ...basis, regionGewaehlt: true })).toBe(false);
  });

  it("fragt nicht, wenn der Hinweis weggeklickt wurde", () => {
    expect(zeigeGebietsFrage({ ...basis, weggeklickt: true })).toBe(false);
  });

  it("fragt niemanden, der nicht angemeldet ist", () => {
    // Ohne Anmeldung gibt es kein Profil, in das die Antwort passt.
    expect(zeigeGebietsFrage({ ...basis, angemeldet: false })).toBe(false);
  });

  it("fragt nicht, solange das Profil noch lädt", () => {
    // Zwischen Anmeldung und /api/preferences steht `regionGewaehlt` noch auf
    // der Vorbelegung false. Ohne diese Bedingung blitzte die Frage bei JEDEM
    // Aufruf ein paar Sekunden auf — auch bei allen, die längst geantwortet
    // haben.
    expect(zeigeGebietsFrage({ ...basis, profilGeladen: false })).toBe(false);
  });

  it("fragt nicht, solange es nur ein erfasstes Gebiet gibt", () => {
    // Eine Frage mit genau einer möglichen Antwort ist keine Frage. Solange
    // Nordfriesland noch keine Daten liefert, bleibt das Band deshalb weg —
    // und erscheint von selbst, sobald die Kommunen im Index stehen.
    expect(zeigeGebietsFrage({ ...basis, erfassteGebiete: ["osnabrueck"] })).toBe(false);
    expect(zeigeGebietsFrage({ ...basis, erfassteGebiete: [] })).toBe(false);
  });
});

describe("gebietsFrageOptionen", () => {
  it("bietet nur Gebiete an, in denen es wirklich etwas zu sehen gibt", () => {
    // Ein geplantes Gebiet als Antwort anzubieten hieße, jemanden auf eine
    // leere App zu schicken.
    expect(gebietsFrageOptionen(["osnabrueck", "sh"])).toEqual([
      { key: "osnabrueck", label: "Landkreis Osnabrück" },
      { key: "sh", label: "Nordfriesland" },
    ]);
    expect(gebietsFrageOptionen(["emsland"])).toEqual([
      { key: "emsland", label: "Emsland" },
    ]);
  });

  it("hält die Reihenfolge der Reiter ein", () => {
    expect(gebietsFrageOptionen(["sh", "osnabrueck"]).map((o) => o.key)).toEqual([
      "osnabrueck",
      "sh",
    ]);
  });
});
