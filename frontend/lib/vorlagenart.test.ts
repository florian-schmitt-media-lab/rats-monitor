import { describe, expect, it } from "vitest";
import { anzeigeArt, artenAusUrl, artErklaerung, artHinweis, farbKlasse } from "./vorlagenart";

describe("anzeigeArt", () => {
  it("deutet Beschluss-Sammelarten nicht mehr um, das macht die Pipeline", () => {
    // Papenburg: seit 2026-10-07 kommt die Art schon als Beschlussvorlage aus
    // `doktypen.vorlagenart_nach_karte`.
    expect(anzeigeArt("papenburg", "Beschlussvorlage")).toBe("Beschlussvorlage");
    expect(anzeigeArt("papenburg", "Sitzungsvorlage")).toBe("Sitzungsvorlage");
  });

  it("liest denselben RIS-Namen je Kommune verschieden", () => {
    // Wangerland führt nur diese eine Art, Beschlüsse und Berichte gemischt.
    expect(anzeigeArt("wangerland", "Sitzungsvorlage")).toBe("Vorlage (allgemein)");
    expect(anzeigeArt("papenburg", "Sitzungsvorlage")).toBe("Sitzungsvorlage");
  });

  it("führt Sammelarten ungetrennt, wo die Quelle Beschluss und Bericht mischt", () => {
    expect(anzeigeArt("uetersen", "Vorlage")).toBe("Vorlage (allgemein)");
    // Itzehoe-Land nennt auch Mitteilungen „Beschlussvorlage“.
    expect(anzeigeArt("itzehoeland", "Beschlussvorlage")).toBe("Vorlage (allgemein)");
    expect(anzeigeArt("melle", "Beschlussvorlage")).toBe("Beschlussvorlage");
  });

  it("fasst Berichte und Mitteilungen zusammen", () => {
    expect(anzeigeArt("sande", "Berichtsvorlage")).toBe("Mitteilung / Bericht");
    expect(anzeigeArt("melle", "Mitteilungsvorlage")).toBe("Mitteilung / Bericht");
  });

  it("lässt einen unbekannten RIS-Namen stehen, statt zu raten", () => {
    expect(anzeigeArt("neuekommune", "Bericht")).toBe("Bericht");
    expect(anzeigeArt("lkos", "Orientierungsvorlage")).toBe("Orientierungsvorlage");
  });

  it("reicht fehlende Angaben unverändert durch", () => {
    expect(anzeigeArt("papenburg", null)).toBeNull();
    expect(anzeigeArt("papenburg", undefined)).toBeUndefined();
  });
});

describe("artenAusUrl", () => {
  it("übersetzt einen alten RIS-Namen in alle Anzeige-Arten, auf die er zeigt", () => {
    // Der Rohwert bleibt: eine Kommune ohne Eintrag führt ihn weiter.
    expect(new Set(artenAusUrl(["Sitzungsvorlage"]))).toEqual(
      new Set(["Sitzungsvorlage", "Vorlage (allgemein)"])
    );
  });

  it("übersetzt den früheren Namen der allgemeinen Vorlage", () => {
    expect(artenAusUrl(["Vorlage (Art nicht unterschieden)"])).toEqual(["Vorlage (allgemein)"]);
  });

  it("lässt Anzeige-Arten und Ungemapptes stehen, ohne Dubletten", () => {
    expect(artenAusUrl(["Beschlussvorlage", "Tischvorlage", "Antrag"])).toEqual([
      "Beschlussvorlage",
      "Tischvorlage",
      "Antrag",
    ]);
    expect(artenAusUrl(["Mitteilungsvorlage"])).toEqual(["Mitteilung / Bericht"]);
  });
});

describe("farbKlasse", () => {
  it("färbt nach der Anzeige-Art, damit Karte und Gruppe übereinstimmen", () => {
    expect(farbKlasse(anzeigeArt("papenburg", "Beschlussvorlage"))).toBe("Beschlussvorlage");
    expect(farbKlasse("Mitteilung / Bericht")).toBe("Mitteilungsvorlage");
    expect(farbKlasse("Vorlage (allgemein)")).toBe("");
    expect(farbKlasse(null)).toBe("");
  });
});

describe("artErklaerung", () => {
  it("erklärt die allgemeine Vorlage, weil ihr Name das nicht selbst sagt", () => {
    expect(artErklaerung("Vorlage (allgemein)")).toMatch(/trennen/);
  });

  it("schweigt bei selbsterklärenden Arten", () => {
    expect(artErklaerung("Beschlussvorlage")).toBeUndefined();
  });
});

describe("artHinweis", () => {
  it("gibt der allgemeinen Vorlage einen kurzen, sichtbaren Hinweis für den Gruppenkopf", () => {
    expect(artHinweis("Vorlage (allgemein)")).toBe("Kommune trennt Beschluss und Mitteilung nicht");
    expect(artHinweis("Antrag")).toBeUndefined();
  });
});
