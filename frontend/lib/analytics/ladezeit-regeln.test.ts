// Regeln der Ladezeit-Messung (reine Logik, ohne DOM). Das Ereignis selbst
// verschickt `ladezeit.ts`; hier steht, was gemessen wird und wie es heißt.
import { describe, it, expect } from "vitest";
import {
  deployKurz, dokumentMesswerte, gueltigeDauer, klickZiel, pdfEtappen, routeVon, rscDauer, sucheLage,
} from "./ladezeit-regeln";

describe("routeVon: Seiten-Vorlage statt voller Pfad", () => {
  // Ohne Vorlage zerfiele der Breakdown in PostHog in eine Zeile je Dokument.
  it("nennt die Startseite heute", () => {
    expect(routeVon("/")).toBe("heute");
  });
  it("nimmt bei Detailseiten nur das erste Segment", () => {
    expect(routeVon("/vorlage/melle/2026-123")).toBe("vorlage");
    expect(routeVon("/person/abc")).toBe("person");
  });
  it("ignoriert Query und Hash", () => {
    expect(routeVon("/explorer?q=kita#oben")).toBe("explorer");
  });
  it("fasst unbekannte Segmente als andere zusammen", () => {
    expect(routeVon("/irgendwas/tief")).toBe("andere");
  });
});

describe("klickZiel: welcher Klick startet eine Seitenwechsel-Messung", () => {
  const ORIGIN = "https://ratsmonitor.example";
  const LINKS = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
  const a = (href: string, extra: Partial<{ target: string; download: boolean }> = {}) =>
    ({ href, target: "", download: false, ...extra });

  it("liefert den Zielpfad eines normalen Klicks auf einen App-Link", () => {
    expect(klickZiel(LINKS, a(`${ORIGIN}/vorlage/melle/1?x=1`), ORIGIN, "/")).toBe("/vorlage/melle/1");
  });
  it("misst nichts, was in einem neuen Tab aufgeht", () => {
    // Mittelklick und Cmd-Klick sind Redaktionsalltag; der neue Tab ist ein
    // voller Seitenaufruf und läuft als `dokument`.
    expect(klickZiel({ ...LINKS, button: 1 }, a(`${ORIGIN}/person/1`), ORIGIN, "/")).toBeNull();
    expect(klickZiel({ ...LINKS, metaKey: true }, a(`${ORIGIN}/person/1`), ORIGIN, "/")).toBeNull();
    expect(klickZiel({ ...LINKS, ctrlKey: true }, a(`${ORIGIN}/person/1`), ORIGIN, "/")).toBeNull();
    expect(klickZiel({ ...LINKS, shiftKey: true }, a(`${ORIGIN}/person/1`), ORIGIN, "/")).toBeNull();
    expect(klickZiel(LINKS, a(`${ORIGIN}/person/1`, { target: "_blank" }), ORIGIN, "/")).toBeNull();
  });
  it("misst keine Downloads und keine fremden Seiten", () => {
    expect(klickZiel(LINKS, a(`${ORIGIN}/api/pdf`, { download: true }), ORIGIN, "/")).toBeNull();
    expect(klickZiel(LINKS, a("https://ris.melle.de/vorlage/1"), ORIGIN, "/")).toBeNull();
    // Ein /api-Link ist ein voller Abruf, kein Seitenwechsel im Router.
    expect(klickZiel(LINKS, a(`${ORIGIN}/api/klick?t=1`), ORIGIN, "/")).toBeNull();
  });
  it("misst keinen Sprung innerhalb derselben Seite", () => {
    expect(klickZiel(LINKS, a(`${ORIGIN}/explorer#treffer`), ORIGIN, "/explorer")).toBeNull();
    expect(klickZiel(LINKS, a(`${ORIGIN}/explorer?q=kita`), ORIGIN, "/explorer")).toBeNull();
  });
});

describe("gueltigeDauer", () => {
  it("rundet auf ganze Millisekunden", () => {
    expect(gueltigeDauer(412.6)).toBe(413);
  });
  it("verwirft Unmögliches und Ausreißer über zwei Minuten", () => {
    // Über zwei Minuten war der Tab eingeschlafen oder der Laptop zu, das ist
    // keine Ladezeit mehr und verzöge jedes p90.
    expect(gueltigeDauer(-1)).toBeNull();
    expect(gueltigeDauer(Number.NaN)).toBeNull();
    expect(gueltigeDauer(120_001)).toBeNull();
    expect(gueltigeDauer(120_000)).toBe(120_000);
    expect(gueltigeDauer(0)).toBe(0);
  });
});

describe("sucheLage: kalt oder warm sagt der Such-Dienst, nicht die Dauer", () => {
  // Eine Dauer-Schwelle wäre zirkulär: die Messung soll ja gerade zeigen, wo
  // die Kaltstart-Dauer liegt.
  it("ohne Header (alter Dienst, CORS) bleibt es unbekannt", () => {
    expect(sucheLage(null)).toEqual({ lage: "unbekannt" });
    expect(sucheLage("abc")).toEqual({ lage: "unbekannt" });
  });
  it("wer nicht auf die DB warten musste, war warm", () => {
    expect(sucheLage("0")).toEqual({ lage: "warm", db_wartezeit_ms: 0 });
    expect(sucheLage("499")).toEqual({ lage: "warm", db_wartezeit_ms: 499 });
  });
  it("wer eine halbe Sekunde und mehr auf die DB wartete, traf den Kaltstart", () => {
    expect(sucheLage("500")).toEqual({ lage: "kalt", db_wartezeit_ms: 500 });
    expect(sucheLage("4800")).toEqual({ lage: "kalt", db_wartezeit_ms: 4800 });
  });
});

describe("dokumentMesswerte: der volle Seitenaufruf", () => {
  const T0 = Date.parse("2026-09-24T10:00:00Z"); // performance.timeOrigin
  const NAV = {
    responseStart: 380.4, domContentLoadedEventEnd: 610, loadEventEnd: 900,
    transferSize: 48_000, type: "navigate",
  };

  it("meldet TTFB als Dauer und die Etappen bis DOM-bereit und geladen", () => {
    const m = dokumentMesswerte(NAV, null, T0);
    expect(m).toMatchObject({ dauer_ms: 380, dom_bereit_ms: 610, geladen_ms: 900, groesse_kb: 47,
                              navigation: "navigate" });
  });

  it("frisch gerechnet: die Seite entstand erst für diesen Aufruf", () => {
    // Der Server schrieb die Erzeugungszeit ins HTML; die Antwort kam 0,4 s danach.
    const erzeugt = new Date(T0 + 50).toISOString();
    expect(dokumentMesswerte(NAV, erzeugt, T0).cache).toBe("frisch");
  });

  it("aus dem Cache: die Seite war schon älter, als sie ankam", () => {
    const erzeugt = new Date(T0 - 4 * 60_000).toISOString();
    expect(dokumentMesswerte(NAV, erzeugt, T0).cache).toBe("cache");
  });

  it("ohne Zeitstempel oder bei verstellter Uhr: unbekannt statt geraten", () => {
    expect(dokumentMesswerte(NAV, null, T0).cache).toBe("unbekannt");
    expect(dokumentMesswerte(NAV, "kaputt", T0).cache).toBe("unbekannt");
    // Erzeugt eine Minute NACH der Ankunft: die Uhr des Rechners geht nach.
    expect(dokumentMesswerte(NAV, new Date(T0 + 60_000).toISOString(), T0).cache).toBe("unbekannt");
  });

  it("lässt Etappen weg, die noch nicht erreicht sind", () => {
    const m = dokumentMesswerte({ ...NAV, loadEventEnd: 0 }, null, T0);
    expect(m).not.toHaveProperty("geladen_ms");
  });
});

describe("rscDauer: der Server-Anteil eines Seitenwechsels", () => {
  it("nimmt den jüngsten RSC-Abruf seit dem Klick", () => {
    const eintraege = [
      { name: "https://x/vorlage/a?_rsc=1", startTime: 100, duration: 900 }, // vor dem Klick
      { name: "https://x/api/explorer-aktuell/os/1", startTime: 1_010, duration: 50 },
      { name: "https://x/vorlage/b?_rsc=2", startTime: 1_020, duration: 2_450.6 },
    ];
    expect(rscDauer(eintraege, 1_000, "/vorlage/b")).toBe(2_451);
  });
  it("fehlt der Eintrag (voller Puffer, Cache), bleibt es leer statt geschätzt", () => {
    expect(rscDauer([{ name: "https://x/vorlage/a?_rsc=1", startTime: 100, duration: 9 }], 1_000, "/vorlage/a"))
      .toBeNull();
  });
  it("übergeht den Prefetch eines anderen Links, der während des Wartens startet", () => {
    const eintraege = [
      { name: "https://x/vorlage/b?_rsc=2", startTime: 1_020, duration: 2_000 },
      { name: "https://x/person/7?_rsc=3", startTime: 1_500, duration: 80 },
    ];
    expect(rscDauer(eintraege, 1_000, "/vorlage/b")).toBe(2_000);
  });
});

describe("deployKurz", () => {
  it("kürzt den Commit auf sieben Zeichen", () => {
    expect(deployKurz("3fb973e0123456789")).toBe("3fb973e");
  });
  it("lässt das Feld ohne Commit weg", () => {
    expect(deployKurz(undefined)).toBeUndefined();
    expect(deployKurz("")).toBeUndefined();
  });
});

describe("pdfEtappen: woraus die Zeit bis zur ersten PDF-Seite besteht", () => {
  // Marken in ms seit Zeitursprung, wie sie der PdfViewer setzt.
  const MARKEN = { start: 1_000, pdfjs: 1_180.4, dokument: 2_430, seiten: 3_100, gerendert: 3_350 };

  it("teilt in pdf.js laden, Dokument öffnen, Seiten vermessen und erste Seite zeichnen", () => {
    expect(pdfEtappen(MARKEN, {
      seiten: 42, fortschritt: { loaded: 262_144, total: 2_097_152 }, workerNeu: true,
    })).toEqual({
      pdfjs_ms: 180, dokument_ms: 1_250, seiten_ms: 670, render_ms: 250,
      seiten: 42, pdf_kb: 2_048, geladen_prozent: 13, worker: "neu",
    });
  });

  it("schweigt zu Größe und Anteil, wenn der Server keine Länge nennt", () => {
    const e = pdfEtappen(MARKEN, { seiten: 3, fortschritt: { loaded: 50_000, total: 0 }, workerNeu: false });
    expect(e).not.toHaveProperty("pdf_kb");
    expect(e).not.toHaveProperty("geladen_prozent");
    expect(e.worker).toBe("warm");
  });

  it("lässt eine unplausible Etappe weg statt sie zu melden", () => {
    const e = pdfEtappen({ ...MARKEN, seiten: Number.NaN }, { seiten: 3, fortschritt: null, workerNeu: false });
    expect(e).not.toHaveProperty("seiten_ms");
    expect(e).not.toHaveProperty("render_ms");
    expect(e.dokument_ms).toBe(1_250);
  });
});
