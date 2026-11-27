import { describe, it, expect } from "vitest";
import { werteKlickAus, zielart, klickDetail } from "./klick";

const SECRET = "testgeheimnis-0123456789abcdef";
const GOLDEN =
  "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQifQ.6YFbMbGvW2RIpzn4NQ9oXv9UC0eKbE6lnFWzQ5dGrC8";
// Dasselbe Token mit `a: "person"`, erzeugt in `test_analytics_pseudonym.py`.
const GOLDEN_PERSON =
  "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQiLCJhIjoicGVyc29uIn0.vGJoZwbo1OJyiv24spKvlje21gPVhbU9UmapELWzqC8";

describe("werteKlickAus", () => {
  it("gibt Ziel, Nutzer und Mail-Id eines gültigen Tokens zurück", () => {
    expect(werteKlickAus(GOLDEN, SECRET)).toEqual({
      ziel: "/pdf?src=melle%2Fa.pdf&q=Windpark",
      nutzer: "0cc7e39bd5398a93",
      mail: "20260824-a1b2c3d4",
      aboArt: null,
      zaehlen: true,
    });
  });

  it("reicht die Abo-Art eines neuen Tokens durch", () => {
    expect(werteKlickAus(GOLDEN_PERSON, SECRET)).toEqual({
      ziel: "/pdf?src=melle%2Fa.pdf&q=Windpark",
      nutzer: "0cc7e39bd5398a93",
      mail: "20260824-a1b2c3d4",
      aboArt: "person",
      zaehlen: true,
    });
  });

  it("führt den Deep-Link samt Query 1:1 weiter", () => {
    // Genau daran hängt der ganze Nutzen: `/pdf?src=…&q=…&stelle=…` springt an
    // die Textstelle. Ginge die Query verloren, landete der Redakteur auf
    // Seite 1 eines 60-Seiten-PDFs.
    const r = werteKlickAus(GOLDEN, SECRET);
    expect(r.ziel).toContain("?src=");
    expect(r.ziel).toContain("&q=Windpark");
  });

  it("leitet ohne gültige Signatur auf / und zählt NICHTS", () => {
    // Es gibt keinen unsignierten Betrieb: gefälschte Klicks sollen die
    // Statistik gar nicht erst erreichen.
    for (const roh of ["", "kaputt", `${GOLDEN}x`, null, undefined]) {
      expect(werteKlickAus(roh as string, SECRET)).toEqual({
        ziel: "/", nutzer: null, mail: "", aboArt: null, zaehlen: false,
      });
    }
  });

  it("zählt ohne Secret nicht", () => {
    expect(werteKlickAus(GOLDEN, "").zaehlen).toBe(false);
  });

  it("härtet das Ziel zusätzlich mit sicheresZiel", () => {
    // Doppelter Boden: selbst ein korrekt signiertes `//evil.example` darf die
    // Route nicht zum Open Redirect machen. Signiert wird von unserer eigenen
    // Python-Seite, aber ein Fehler dort darf hier nicht durchschlagen.
    const nutzlast = Buffer.from(
      JSON.stringify({ z: "/\\evil.example", n: "x", m: "y" }),
    ).toString("base64url");
    const { createHmac } = require("crypto") as typeof import("crypto");
    const sig = createHmac("sha256", SECRET).update(`klick:${nutzlast}`).digest("base64url");
    const r = werteKlickAus(`${nutzlast}.${sig}`, SECRET);
    expect(r.ziel).toBe("/");
  });
});

describe("zielart", () => {
  it("ist das erste Pfadsegment, ohne Query", () => {
    expect(zielart("/pdf?src=x&q=y")).toBe("pdf");
    expect(zielart("/vorlage/melle/2026-123")).toBe("vorlage");
    expect(zielart("/")).toBe("start");
    expect(zielart("")).toBe("start");
  });
  it("der Feedback-Knopf einer Mail zählt als eigene Art, nicht als Startseite", () => {
    expect(zielart("/?feedback-mail=abc.def")).toBe("feedback");
    expect(zielart("/?feedback-mail=")).toBe("feedback");
  });
});

describe("klickDetail", () => {
  it("trägt abo_art nur, wenn das Token eine Art kennt", () => {
    expect(klickDetail(werteKlickAus(GOLDEN_PERSON, SECRET))).toEqual({
      mail: "20260824-a1b2c3d4",
      zielart: "pdf",
      abo_art: "person",
    });
    // Alte Tokens: das Feld fehlt ganz, statt als leerer Wert zu erscheinen.
    // Der Rollup zählt fehlend als „unbekannt".
    expect(klickDetail(werteKlickAus(GOLDEN, SECRET))).toEqual({
      mail: "20260824-a1b2c3d4",
      zielart: "pdf",
    });
  });
});
