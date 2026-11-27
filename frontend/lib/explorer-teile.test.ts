import { describe, expect, it } from "vitest";
import {
  AKTUELL_TEILE,
  deuteTeil,
  gebietsTeil,
  teileZusammen,
  teilVon,
  teilVonRecord,
  type AktuellTeil,
} from "./explorer-teile";
import { ARCHIV_TEILE, archivTeilVon } from "./explorer-archiv";

/**
 * Der Explorer-Bestand kommt nicht mehr als Props der Seite, sondern aus
 * `/api/explorer-aktuell/[gebiet]/[teil]`: Vercel weist jede vorgerenderte Antwort ueber
 * 19,07 MiB ab, und `/explorer` lag am 2026-09-23 bei 18,52 MiB. Diese Datei
 * haelt die reine Logik: welcher Eintrag in welchen Teil, und wie die Teile im
 * Browser wieder zu genau den Props werden, die die Seite vorher geliefert hat.
 */

function teil(nr: number, over: Partial<AktuellTeil> = {}): AktuellTeil {
  return {
    v: 1,
    gebiet: "osnabrueck",
    teil: nr,
    teile: AKTUELL_TEILE,
    meta: { schnitt: "2026-03-01", archiv: [], beschlussArten: ["angenommen"] },
    vorlagen: [],
    sitzungen: [],
    summarySegments: {},
    entityChips: {},
    beschlussStatus: {},
    gremien: {},
    ocrUrls: [],
    ...over,
  };
}

describe("teilVon", () => {
  // Die Werte sind festgenagelt: aendert sich die Hashfunktion, landen alle
  // Eintraege in anderen Teilen. Das ist erlaubt, soll aber nie aus Versehen
  // passieren.
  it("haengt fest an der Id", () => {
    expect(teilVon("musterstadt:9100185", 12)).toBe(3);
    expect(teilVon("melle:4711", 12)).toBe(3);
    expect(teilVon("wilhelmshaven:12", 12)).toBe(9);
  });

  it("liegt im Bereich", () => {
    for (let i = 0; i < 500; i++) {
      const t = teilVon(`x:${i}`, AKTUELL_TEILE);
      expect(t).toBeGreaterThanOrEqual(0);
      expect(t).toBeLessThan(AKTUELL_TEILE);
    }
  });

  it("ist dieselbe Zuordnung wie beim Archiv", () => {
    for (const id of ["musterstadt:9100185", "melle:4711", "wilhelmshaven:12"]) {
      expect(archivTeilVon(id)).toBe(teilVon(id, ARCHIV_TEILE));
    }
  });
});

describe("teilVonRecord", () => {
  it("legt jeden Schluessel in genau einen Teil", () => {
    const rec: Record<string, number> = {};
    for (let i = 0; i < 200; i++) rec[`k${i}`] = i;
    const gesehen = new Map<string, number>();
    for (let t = 0; t < AKTUELL_TEILE; t++) {
      for (const k of Object.keys(teilVonRecord(rec, t, AKTUELL_TEILE))) {
        gesehen.set(k, (gesehen.get(k) ?? 0) + 1);
      }
    }
    expect(gesehen.size).toBe(200);
    expect([...gesehen.values()].every((n) => n === 1)).toBe(true);
  });
});

describe("deuteTeil", () => {
  it("nimmt einen vollstaendigen Teil an", () => {
    expect(deuteTeil(teil(3), AKTUELL_TEILE, "osnabrueck")?.teil).toBe(3);
  });

  it("lehnt Unbrauchbares ab", () => {
    expect(deuteTeil(null, AKTUELL_TEILE, "osnabrueck")).toBeNull();
    expect(deuteTeil([], AKTUELL_TEILE, "osnabrueck")).toBeNull();
    expect(deuteTeil({ ...teil(0), vorlagen: undefined }, AKTUELL_TEILE, "osnabrueck")).toBeNull();
    expect(deuteTeil({ ...teil(0), gremien: null }, AKTUELL_TEILE, "osnabrueck")).toBeNull();
    expect(deuteTeil({ ...teil(0), meta: undefined }, AKTUELL_TEILE, "osnabrueck")).toBeNull();
  });

  // Ein alter Client (N Teile) gegen einen neuen Server (M Teile) holte sonst
  // 0..N-1, alle mit 200, und fuegte still nur einen Bruchteil zusammen.
  it("lehnt eine andere Teilezahl ab", () => {
    expect(deuteTeil(teil(0, { teile: AKTUELL_TEILE + 4 }), AKTUELL_TEILE, "osnabrueck")).toBeNull();
  });

  // Ein Teil eines anderen Gebiets darf nie in den Bestand geraten: er
  // brächte Kommunen mit, die dieses Gebiet nie zeigen soll.
  it("lehnt einen Teil eines anderen Gebiets ab", () => {
    expect(deuteTeil(teil(0), AKTUELL_TEILE, "sh")).toBeNull();
  });
});

describe("teileZusammen", () => {
  const v = (id: string, freigabedatum: string) => ({ id, freigabedatum }) as never;
  const s = (id: string, sitzungsdatum: string) => ({ id, sitzungsdatum }) as never;

  it("fuegt Listen neueste zuerst zusammen und Maps per Schluessel", () => {
    const daten = teileZusammen([
      teil(1, {
        vorlagen: [v("a", "2026-05-01")],
        sitzungen: [s("s1", "2026-04-01")],
        summarySegments: { a: [] },
        beschlussStatus: { a: { ergebnis: "angenommen" } as never },
        gremien: { melle: [] },
        ocrUrls: ["u1"],
      }),
      teil(0, {
        vorlagen: [v("b", "2026-06-01"), v("c", "2026-04-01")],
        sitzungen: [s("s2", "2026-05-01")],
        entityChips: { b: [] },
        gremien: { bramsche: [] },
        ocrUrls: ["u2"],
      }),
    ]);
    expect(daten.data.map((x) => x.id)).toEqual(["b", "a", "c"]);
    expect(daten.sitzungen.map((x) => x.id)).toEqual(["s2", "s1"]);
    expect(Object.keys(daten.summarySegments)).toEqual(["a"]);
    expect(Object.keys(daten.entityChips)).toEqual(["b"]);
    expect(Object.keys(daten.beschlussStatus)).toEqual(["a"]);
    expect(Object.keys(daten.gremien).sort()).toEqual(["bramsche", "melle"]);
    expect([...daten.ocrUrls].sort()).toEqual(["u1", "u2"]);
  });

  it("nimmt die Metadaten aus dem niedrigsten Teil, egal in welcher Reihenfolge", () => {
    const daten = teileZusammen([
      teil(2, { meta: { schnitt: "spaet", archiv: [], beschlussArten: [] } }),
      teil(0, { meta: { schnitt: "2026-03-01", archiv: [], beschlussArten: ["x"] } }),
    ]);
    expect(daten.schnitt).toBe("2026-03-01");
    expect(daten.beschlussArten).toEqual(["x"]);
  });

  it("entfernt Doppelte per Id", () => {
    const daten = teileZusammen([
      teil(0, { vorlagen: [v("a", "2026-05-01")] }),
      teil(1, { vorlagen: [v("a", "2026-05-01")] }),
    ]);
    expect(daten.data).toHaveLength(1);
  });
});

describe("gebietsTeil", () => {
  // Der Bestand je Gebiet: eine Osnabrücker Redakteurin sieht Nordfriesland nie
  // (lib/regionen.applyRegion), also lädt sie es auch nicht. Die Zuordnung
  // folgt derselben Regel wie applyRegion; Gremien, Beschluss-Status und
  // OCR-Adressen hängen am Slug ihrer Kommune.
  const BASE = "https://gcs.example/bucket";
  type R = { id: string; slug: string; stadt: string; freigabedatum?: string | null; sitzungsdatum?: string };
  const roh = {
    vorlagen: [
      { id: "melle:1", slug: "melle", stadt: "Melle", freigabedatum: "2026-05-01" },
      { id: "amtsylt:1", slug: "amtsylt", stadt: "Amt Landschaft Sylt", freigabedatum: "2026-05-01" },
      { id: "ohne:1", slug: "ohne", stadt: "", freigabedatum: null },
    ] as R[],
    sitzungen: [
      { id: "amtsylt:s1", slug: "amtsylt", stadt: "Amt Landschaft Sylt", sitzungsdatum: "2026-04-01" },
      { id: "melle:s1", slug: "melle", stadt: "Melle", sitzungsdatum: "2026-04-01" },
    ] as R[],
    gremien: { melle: [], amtsylt: [], fremd: [] } as never,
    beschlussStatus: { "melle:1": {}, "amtsylt:1": {}, "fremd:9": {} } as never,
    ocrUrls: [`${BASE}/melle/vorlagen/1.pdf`, `${BASE}/amtsylt/sitzungen/7/p.pdf`, "https://anderswo/x.pdf"],
  };

  // Mit teile = 1 ist alles in Teil 0 — hier geht es nur um die Gebiete.
  const osna = gebietsTeil(roh, "osnabrueck", 0, 1, BASE);
  const sh = gebietsTeil(roh, "sh", 0, 1, BASE);

  it("legt Vorlagen und Sitzungen in ihr Gebiet, Kommunenloses nach Osnabrück", () => {
    expect(osna.vorlagen.map((v) => v.id)).toEqual(["melle:1", "ohne:1"]);
    expect(sh.vorlagen.map((v) => v.id)).toEqual(["amtsylt:1"]);
    expect(osna.sitzungen.map((s) => s.id)).toEqual(["melle:s1"]);
    expect(sh.sitzungen.map((s) => s.id)).toEqual(["amtsylt:s1"]);
  });

  it("legt Gremien, Beschluss-Status und OCR-Adressen zum Gebiet ihrer Kommune", () => {
    expect(Object.keys(sh.gremien)).toContain("amtsylt");
    expect(Object.keys(sh.gremien)).not.toContain("melle");
    expect(Object.keys(osna.beschlussStatus)).toContain("melle:1");
    expect(Object.keys(osna.beschlussStatus)).not.toContain("amtsylt:1");
    expect(sh.ocrUrls).toContain(`${BASE}/amtsylt/sitzungen/7/p.pdf`);
    expect(sh.ocrUrls).not.toContain(`${BASE}/melle/vorlagen/1.pdf`);
  });

  // Eine Kommune ohne einen einzigen Eintrag im Aktuell-Fenster (etwa nur im
  // Archiv) lässt sich keinem Gebiet zuordnen. Dann lieber in jedem Gebiet
  // mitliefern als in einem still fehlen.
  it("liefert Unzuordenbares in jedem Gebiet mit", () => {
    for (const t of [osna, sh]) {
      expect(Object.keys(t.gremien)).toContain("fremd");
      expect(Object.keys(t.beschlussStatus)).toContain("fremd:9");
      expect(t.ocrUrls).toContain("https://anderswo/x.pdf");
    }
  });

  // Ein Slug mit Eintraegen in zwei Gebieten (etwa ein Eintrag ohne Kommune,
  // der zum Standard-Gebiet faellt) ist mehrdeutig: dann in jedes Gebiet,
  // statt nach dem zufaellig ersten Eintrag zu raten.
  it("liefert einen mehrdeutigen Slug in jedem Gebiet mit", () => {
    const gemischt = {
      ...roh,
      vorlagen: [
        { id: "amtsylt:0", slug: "amtsylt", stadt: "", freigabedatum: null },
        ...roh.vorlagen,
      ] as R[],
    };
    for (const g of ["osnabrueck", "sh"] as const) {
      expect(Object.keys(gebietsTeil(gemischt, g, 0, 1, BASE).gremien)).toContain("amtsylt");
    }
  });

  it("verteilt jeden Eintrag eines Gebiets auf genau einen Teil", () => {
    const ids = new Map<string, number>();
    for (let t = 0; t < 3; t++) {
      for (const v of gebietsTeil(roh, "osnabrueck", t, 3, BASE).vorlagen) {
        ids.set(v.id, (ids.get(v.id) ?? 0) + 1);
      }
    }
    expect([...ids.keys()].sort()).toEqual(["melle:1", "ohne:1"]);
    expect([...ids.values()].every((n) => n === 1)).toBe(true);
  });
});
