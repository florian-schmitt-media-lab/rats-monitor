import { describe, it, expect } from "vitest";
import {
  emptyStateFor,
  highlightPlainText,
  KUERZUNGS_MARKER,
  plainTextMatches,
  textExcerpt,
  SCAN_TEXT_SCHWELLE,
} from "./pdf-empty-state";

describe("emptyStateFor", () => {
  it("erkennt einen Scan: Suchbegriff gesetzt, 0 Treffer, TextLayer praktisch leer", () => {
    expect(emptyStateFor(0, 0, "Ostviertel")).toBe("scan");
  });

  it("meldet bei vorhandenem TextLayer und 0 Treffern nur 'kein-treffer'", () => {
    expect(emptyStateFor(48_000, 0, "Ostviertel")).toBe("kein-treffer");
  });

  it("schweigt, sobald es Treffer gibt", () => {
    expect(emptyStateFor(48_000, 3, "Ostviertel")).toBe(null);
  });

  it("schweigt ohne Suchbegriff, auch bei leerem TextLayer", () => {
    expect(emptyStateFor(0, 0, "")).toBe(null);
    expect(emptyStateFor(0, 0, "   ")).toBe(null);
  });

  it("meldet keinen Scan, wenn es trotz leerem TextLayer Treffer gibt", () => {
    // Kann bei einem Teil-OCR-PDF vorkommen: wenig Text, aber der passt.
    expect(emptyStateFor(0, 1, "Ostviertel")).toBe(null);
  });

  it("trennt an der Schwelle: 199 = Scan, 200 und 201 = Text vorhanden", () => {
    expect(emptyStateFor(199, 0, "Ostviertel")).toBe("scan");
    expect(emptyStateFor(200, 0, "Ostviertel")).toBe("kein-treffer");
    expect(emptyStateFor(201, 0, "Ostviertel")).toBe("kein-treffer");
  });
});

describe("highlightPlainText", () => {
  it("zerlegt den Text in Treffer- und Zwischenstuecke", () => {
    expect(
      highlightPlainText("Erschliessung des Ostviertels 2027", ["Ostviertel"])
    ).toEqual([
      { text: "Erschliessung des ", hit: false },
      { text: "Ostviertel", hit: true },
      { text: "s 2027", hit: false },
    ]);
  });

  it("erbt die Toleranz des PDF-Matchers (Diakritika, Gross-/Kleinschreibung)", () => {
    expect(highlightPlainText("Die Strassenbaumassnahme", ["straßenbau"])).toEqual(
      [
        { text: "Die ", hit: false },
        { text: "Strassenbau", hit: true },
        { text: "massnahme", hit: false },
      ]
    );
  });

  it("legt ueberlappende Treffer mehrerer Begriffe zu einem zusammen", () => {
    expect(highlightPlainText("Neubau Feuerwache Kirchfeld", ["Feuerwache", "wache Kir"])).toEqual([
      { text: "Neubau ", hit: false },
      { text: "Feuerwache Kir", hit: true },
      { text: "chfeld", hit: false },
    ]);
  });

  it("liefert ohne Treffer genau ein unmarkiertes Stueck", () => {
    expect(highlightPlainText("Nur Text", ["Ostviertel"])).toEqual([
      { text: "Nur Text", hit: false },
    ]);
  });

  it("markiert einen Treffer ganz am Anfang und ganz am Ende ohne leere Stuecke", () => {
    expect(highlightPlainText("Rat tagt", ["Rat", "tagt"])).toEqual([
      { text: "Rat", hit: true },
      { text: " ", hit: false },
      { text: "tagt", hit: true },
    ]);
  });
});

describe("textExcerpt", () => {
  // Gut erkennbarer Fuelltext, damit die Fenstergrenzen im Test ablesbar sind.
  const fuell = (n: number) => "x".repeat(n);

  it("schneidet einen Treffer mitten im langen Text auf sein Umfeld zu", () => {
    const text = `${fuell(500)}Ostviertel${fuell(500)}`;
    const aus = textExcerpt(text, plainTextMatches(text, ["Ostviertel"]), 20);
    expect(aus.gekuerzt).toBe(true);
    expect(aus.segments).toEqual([
      { text: KUERZUNGS_MARKER, hit: false },
      { text: fuell(20), hit: false },
      { text: "Ostviertel", hit: true },
      { text: fuell(20), hit: false },
      { text: KUERZUNGS_MARKER, hit: false },
    ]);
  });

  it("laesst kurzen Text unangetastet und meldet keine Kuerzung", () => {
    const text = "Der Rat beschliesst den Bebauungsplan Ostviertel.";
    const aus = textExcerpt(text, plainTextMatches(text, ["Ostviertel"]), 300);
    expect(aus.gekuerzt).toBe(false);
    expect(aus.segments.map((s) => s.text).join("")).toBe(text);
    expect(aus.segments.filter((s) => s.hit)).toEqual([
      { text: "Ostviertel", hit: true },
    ]);
  });

  it("setzt am Textanfang keinen fuehrenden und am Textende keinen schliessenden Marker", () => {
    const anfang = `Ostviertel${fuell(500)}`;
    const a = textExcerpt(anfang, plainTextMatches(anfang, ["Ostviertel"]), 10);
    expect(a.segments[0]).toEqual({ text: "Ostviertel", hit: true });
    expect(a.segments[a.segments.length - 1]).toEqual({
      text: KUERZUNGS_MARKER,
      hit: false,
    });

    const ende = `${fuell(500)}Ostviertel`;
    const e = textExcerpt(ende, plainTextMatches(ende, ["Ostviertel"]), 10);
    expect(e.segments[0]).toEqual({ text: KUERZUNGS_MARKER, hit: false });
    expect(e.segments[e.segments.length - 1]).toEqual({
      text: "Ostviertel",
      hit: true,
    });
  });

  it("legt nah beieinander liegende Treffer in EIN Fenster (nur ein Marker dazwischen entfaellt)", () => {
    const text = `${fuell(100)}Rat${fuell(10)}Rat${fuell(100)}`;
    const aus = textExcerpt(text, plainTextMatches(text, ["Rat"]), 20);
    const marker = aus.segments.filter((s) => s.text === KUERZUNGS_MARKER);
    expect(marker).toHaveLength(2); // nur aussen, nicht zwischen den Treffern
    expect(aus.segments.filter((s) => s.hit)).toHaveLength(2);
    expect(aus.segments.map((s) => s.text).join("")).toContain(
      `Rat${fuell(10)}Rat`
    );
  });

  it("trennt weit auseinander liegende Treffer durch einen Marker", () => {
    const text = `${fuell(100)}Rat${fuell(500)}Rat${fuell(100)}`;
    const aus = textExcerpt(text, plainTextMatches(text, ["Rat"]), 20);
    expect(aus.segments.filter((s) => s.text === KUERZUNGS_MARKER)).toHaveLength(
      3
    );
    expect(aus.gekuerzt).toBe(true);
  });

  it("zeigt ohne Treffer den Anfang des Textes und meldet die Kuerzung", () => {
    const text = fuell(1000);
    const aus = textExcerpt(text, [], 20);
    expect(aus.gekuerzt).toBe(true);
    expect(aus.segments).toEqual([
      { text: fuell(40), hit: false },
      { text: KUERZUNGS_MARKER, hit: false },
    ]);
  });
});

describe("SCAN_TEXT_SCHWELLE", () => {
  it("liegt bei 200 Zeichen ueber das gesamte Dokument", () => {
    expect(SCAN_TEXT_SCHWELLE).toBe(200);
  });
});
