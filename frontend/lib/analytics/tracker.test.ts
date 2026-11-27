import { describe, it, expect, beforeEach, vi } from "vitest";
import {
  trackSeite,
  trackFeature,
  __trackerTestApi as api,
} from "./tracker";
import type { WireBatch } from "./types";

let gesendet: WireBatch[];

function neu(overrides: Parameters<typeof api.reset>[0] = {}) {
  gesendet = [];
  api.reset({
    now: () => 1_000_000,
    send: (b) => gesendet.push(b),
    optedOut: () => false,
    sendenErlaubt: () => true,
    sichtbar: () => true,
    ...overrides,
  });
}

beforeEach(() => neu());

describe("Verweildauer: Differenz-Segmente statt Latch", () => {
  it("erzeugt bei hidden → visible → hidden ZWEI Segmente", () => {
    // Der Latch aus v1 schickte die Verweildauer genau einmal und liess alles
    // danach unter den Tisch fallen: wer nach der Mittagspause zurückkam, war
    // für die Statistik den ganzen Nachmittag nicht mehr da.
    let jetzt = 1_000;
    api.setSeams({ now: () => jetzt });
    api.starteSegment("/explorer");

    jetzt = 61_000;
    api.applyVisibility(true); // 60 s sichtbar
    jetzt = 100_000;
    api.applyVisibility(false); // zurück
    jetzt = 130_000; // 30 s sichtbar
    api.applyVisibility(true);

    const dauern = gesendet.flatMap((b) => b.events).filter((e) => e.art === "dauer");
    expect(dauern.map((e) => e.dauerMs)).toEqual([60_000, 30_000]);
  });

  it("schliesst beim Pfadwechsel das Segment des ALTEN Pfads", () => {
    // Jedes Segment trägt genau eine Seite; sonst liesse sich „Verweildauer nur
    // auf Vorlagen-Detailseiten" nie beantworten.
    let jetzt = 0;
    api.setSeams({ now: () => jetzt });
    api.starteSegment("/explorer");
    jetzt = 5_000;
    trackSeite("/vorlage/melle/2026-123");
    jetzt = 9_000;
    api.applyVisibility(true);

    const events = gesendet.flatMap((b) => b.events);
    expect(events.filter((e) => e.art === "dauer")).toEqual([
      { art: "dauer", zeit: expect.any(String), pfad: "/explorer", dauerMs: 5_000 },
      { art: "dauer", zeit: expect.any(String), pfad: "/vorlage/melle/2026-123", dauerMs: 4_000 },
    ]);
  });

  it("startet die Uhr NICHT in einem verborgenen Tab", () => {
    // Ein per Mittelklick im Hintergrund geöffneter Treffer ist die normale
    // Arbeitsweise einer Redakteurin. Ohne diesen Guard liefe die Uhr dort ab
    // dem Mount, und wird der Tab geschlossen, ohne je sichtbar gewesen zu
    // sein, meldete `pagehide` die ganze Hintergrund-Lebenszeit als sichtbare
    // Zeit. Der Rollup kappt erst über 60 min — 25 Phantom-Minuten kämen
    // ungekappt durch, und im Journal wären sie von echter Arbeit nicht mehr
    // zu unterscheiden.
    let jetzt = 0;
    neu({ now: () => jetzt, sichtbar: () => false });
    trackSeite("/explorer");
    jetzt = 600_000;
    api.applyVisibility(true); // Tab wird geschlossen, war nie sichtbar

    const dauern = gesendet.flatMap((b) => b.events).filter((e) => e.art === "dauer");
    expect(dauern).toEqual([]);
    // Der Seitenaufruf selbst zählt trotzdem — geöffnet wurde die Seite ja.
    expect(gesendet.flatMap((b) => b.events).some((e) => e.art === "seite")).toBe(true);
  });

  it("nimmt die Uhr auf, sobald der Tab sichtbar wird", () => {
    let jetzt = 0;
    let sichtbar = false;
    neu({ now: () => jetzt, sichtbar: () => sichtbar });
    trackSeite("/explorer");
    jetzt = 600_000;
    sichtbar = true;
    api.applyVisibility(false); // Tab kommt in den Vordergrund
    jetzt = 630_000;
    api.applyVisibility(true);

    const dauern = gesendet.flatMap((b) => b.events).filter((e) => e.art === "dauer");
    expect(dauern.map((e) => e.dauerMs)).toEqual([30_000]);
  });

  it("zählt ohne laufende Uhr kein Segment", () => {
    api.applyVisibility(true);
    expect(gesendet.flatMap((b) => b.events).filter((e) => e.art === "dauer")).toEqual([]);
  });
});

describe("Seitenerfassung", () => {
  it("meldet jeden Pfad, auch unbekannte", () => {
    trackSeite("/voellig/neue/route");
    api.flush();
    expect(gesendet[0].events[0]).toMatchObject({ art: "seite", pfad: "/voellig/neue/route" });
  });

  it("sendet die Query NIE mit", () => {
    // Recherchegeheimnis: `/pdf?q=Windpark` trüge den Suchbegriff nutzerbezogen
    // ins Journal. Der Server schneidet zusätzlich ab (doppelter Boden).
    trackSeite("/pdf?src=melle%2Fa.pdf&q=Windpark&stelle=xyz");
    api.flush();
    expect(gesendet[0].events[0].pfad).toBe("/pdf");
  });

  it("meldet denselben Pfad nicht zweimal hintereinander", () => {
    trackSeite("/explorer");
    trackSeite("/explorer");
    api.flush();
    expect(gesendet[0].events.filter((e) => e.art === "seite")).toHaveLength(1);
  });
});

describe("Batches", () => {
  it("trägt je Flush eine neue Batch-Id und eine Client-Zeit", () => {
    trackSeite("/a");
    api.flush();
    trackSeite("/b");
    api.flush();
    expect(gesendet).toHaveLength(2);
    expect(gesendet[0].batch).not.toBe(gesendet[1].batch);
    expect(gesendet[0].batch).toMatch(/[0-9a-f-]{8,}/);
    expect(gesendet[0].erstellt).toMatch(/^\d{4}-\d{2}-\d{2}T/);
  });

  it("flusht zwischendurch, wenn die Queue voll läuft", () => {
    for (let i = 0; i < 105; i++) trackFeature("filter_used");
    expect(gesendet).toHaveLength(1);
    expect(gesendet[0].events).toHaveLength(100);
  });

  it("sendet nichts, wenn die Queue leer ist", () => {
    api.flush();
    expect(gesendet).toEqual([]);
  });
});

describe("Features", () => {
  it("nimmt Detail-Felder mit", () => {
    trackFeature("pdf_opened", { dokument: "melle/vorlagen/x/00_vorlage.pdf", weg: "inline" });
    api.flush();
    expect(gesendet[0].events[0]).toMatchObject({
      art: "feature",
      name: "pdf_opened",
      detail: { dokument: "melle/vorlagen/x/00_vorlage.pdf", weg: "inline" },
    });
  });
});

describe("Wer nicht gezählt werden will", () => {
  it("sendet bei Opt-out nichts und sammelt auch nichts", () => {
    neu({ optedOut: () => true });
    trackSeite("/explorer");
    trackFeature("filter_used");
    api.starteSegment("/explorer");
    api.applyVisibility(true);
    expect(gesendet).toEqual([]);
    expect(api.queueSize()).toBe(0);
  });

  it("sendet ausserhalb der Produktion nichts", () => {
    // Preview-Deploys und `next dev` dürfen die Zahlen der Redaktion nicht
    // verfälschen — die eigene Entwicklungsarbeit des Betreibers ist keine Nutzung.
    neu({ sendenErlaubt: () => false });
    trackSeite("/explorer");
    api.flush();
    expect(gesendet).toEqual([]);
  });
});


describe("PostHog-Sitzung", () => {
  it("stempelt jedes Ereignis mit der Sitzung des Browser-Skripts", async () => {
    const { registriereSitzungsquelle } = await import("./tracker");
    const flush = api.flush;
    const sid = "0192a4b5-6c7d-7e8f-9a0b-1c2d3e4f5a6b";
    trackSeite("/explorer");               // liegt noch in der Queue, bevor PostHog startet
    registriereSitzungsquelle(() => sid);  // PostHog ist bereit
    trackFeature("pdf_opened", { weg: "tab" });
    flush();
    const events = gesendet.flatMap((b) => b.events);
    expect(events.length).toBeGreaterThanOrEqual(2);
    expect(events.every((e) => e.sitzung === sid)).toBe(true);
  });

  it("stempelt nichts, solange keine Sitzung bekannt ist", async () => {
    const flush = api.flush;
    trackFeature("pdf_opened", { weg: "tab" });
    flush();
    expect(gesendet.flatMap((b) => b.events).every((e) => e.sitzung === undefined)).toBe(true);
  });
});
