import { describe, it, expect } from "vitest";
import {
  bearbeitenHref,
  erfolgHref,
  geaendertAusSuche,
  geaendertHref,
  THEMEN_UEBERSICHT,
  neuHref,
  satzAusParam,
  titelAusSuche,
} from "./themen-seite";

describe("neuHref", () => {
  it("nimmt den Satz mit auf den Anlege-Bildschirm", () => {
    // Der Satz aus der Eingabezeile ist das EINZIGE, was die Übersicht an den
    // Anlege-Bildschirm übergibt — er reist in der Adresse, damit der Schritt
    // neu laden und teilbar bleibt.
    expect(neuHref("Windpark bei Glane")).toBe(
      "/themen-monitoring/neu?satz=Windpark+bei+Glane"
    );
  });
});

describe("satzAusParam", () => {
  it("liest den Satz aus der Adresse zurück", () => {
    expect(satzAusParam("Windpark bei Glane")).toBe("Windpark bei Glane");
  });

  it("liefert für einen fehlenden oder leeren Parameter nichts", () => {
    // Der Anlege-Bildschirm ist auch ohne Satz erreichbar (Lesezeichen,
    // Direktaufruf). Dann steht dort das leere Feld, kein Fehler.
    expect(satzAusParam(undefined)).toBe("");
    expect(satzAusParam("   ")).toBe("");
  });

  it("nimmt bei doppeltem Parameter den ersten Wert", () => {
    // `?satz=a&satz=b` kommt als Array an. Zwei Sätze zu verketten ergäbe
    // einen Satz, den niemand geschrieben hat.
    expect(satzAusParam(["erster", "zweiter"])).toBe("erster");
  });
});

describe("erfolgHref und titelAusSuche", () => {
  it("trägt den Titel des angelegten Themas zurück in die Übersicht", () => {
    // Nach dem Abonnieren wechselt der Bildschirm zurück auf die Liste. Die
    // Bestätigung muss den Wechsel überleben, also reist sie in der Adresse.
    // Die Übersicht ist seit 2026-10 die Themen-Kachel auf /abos.
    const href = erfolgHref("Windpark Glane");
    expect(href).toBe("/abos?art=themen&neu=Windpark+Glane");
    expect(titelAusSuche(new URL(`https://x${href}`).search)).toBe("Windpark Glane");
  });

  it("liefert ohne den Parameter nichts", () => {
    expect(titelAusSuche("")).toBe("");
    expect(titelAusSuche("?reiter=beispiele")).toBe("");
  });
});

describe("bearbeitenHref", () => {
  it("führt auf den Bearbeiten-Bildschirm des Themas", () => {
    expect(bearbeitenHref("abo_k3f9x2m1")).toBe(
      "/themen-monitoring/abo_k3f9x2m1/bearbeiten"
    );
  });

  it("kodiert die Id, statt der Adresse zu vertrauen", () => {
    expect(bearbeitenHref("a b/c")).toBe("/themen-monitoring/a%20b%2Fc/bearbeiten");
  });
});

describe("geaendertHref und geaendertAusSuche", () => {
  it("bringt Titel und Id über den Seitenwechsel", () => {
    // Der Titel trägt die Meldung, die Id markiert die richtige Karte. Titel
    // sind nicht eindeutig, und der Bearbeiten-Bildschirm ändert ihn ja gerade.
    const href = geaendertHref("Freibad Fürstenau", "abo_k3f9x2m1");
    expect(href.startsWith("/abos?art=themen&")).toBe(true);
    expect(geaendertAusSuche(href.slice(href.indexOf("?")))).toEqual({
      titel: "Freibad Fürstenau",
      id: "abo_k3f9x2m1",
    });
  });

  it("liest alte Links ohne Id weiter", () => {
    // Ein offener Tab von vor dem Umbau zeigt dann die Meldung ohne Markierung.
    expect(geaendertAusSuche("?geaendert=Freibad")).toEqual({ titel: "Freibad", id: "" });
  });

  it("bleibt ohne Titel auf der nackten Übersicht", () => {
    expect(geaendertHref("  ", "abo_1")).toBe(THEMEN_UEBERSICHT);
    expect(THEMEN_UEBERSICHT).toBe("/abos?art=themen");
    expect(geaendertAusSuche("?neu=Freibad")).toEqual({ titel: "", id: "" });
  });
});
