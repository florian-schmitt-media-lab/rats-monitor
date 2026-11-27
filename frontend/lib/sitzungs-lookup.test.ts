import { describe, it, expect } from "vitest";
import {
  sitzungsSchluessel,
  buildSitzungsLookup,
  sitzungsTermineFuer,
  sitzungPfadFuerBeratung,
  buildSitzungenIndex,
} from "./sitzungs-lookup";
import type { Sitzung } from "./sitzungen";

const TOP = {
  nummer: "1",
  betreff: "Eröffnung",
  oeffentlich: true,
  reihenfolge: 0,
  vorlage_source_id: null,
  vorlagennummer: null,
  vorlage_id: null,
  beschlussart: null,
  bemerkung: null,
};

const sitzung = (over: Partial<Sitzung> = {}): Sitzung => ({
  id: "musterstadt:9100296",
  slug: "musterstadt",
  stadt: "Musterstadt",
  source_id: "9100296",
  gremium: "Rat der Stadt Musterstadt",
  sitzungsdatum: "2026-05-19",
  oeffentlich: 1,
  detail_url: null,
  dokumente: [
    { doktyp: "protokoll", label: "Niederschrift", status: null, freigabedatum: null, url: "u" },
  ],
  tops: [TOP],
  ...over,
});

describe("sitzungsSchluessel", () => {
  it("bindet Kommune, Gremium und Tag zu EINEM Schlüssel", () => {
    expect(sitzungsSchluessel("melle", "Rat der Stadt Melle", "2026-05-19")).toBe(
      "melle|rat der stadt melle|2026-05-19"
    );
  });

  it("streift das 'Sitzung des …'-Präfix", () => {
    // sitzungen.json übernimmt bei manchen Quellen den SITZUNGSnamen, die
    // Beratungsfolge nennt das Gremium. Ohne Angleichung träfe nichts.
    expect(sitzungsSchluessel("bohmte", "Sitzung des Verwaltungsausschusses", "2026-05-05")).toBe(
      sitzungsSchluessel("bohmte", "Verwaltungsausschusses", "2026-05-05")
    );
  });

  it("streift den angehängten Sitzungszähler", () => {
    // Probetal hängt an jeden Sitzungsnamen die laufende Nummer des Jahres
    // ("Verwaltungsausschuss, 2/2026"). Das ist kein anderes Gremium.
    expect(sitzungsSchluessel("probetal", "Verwaltungsausschuss, 2/2026", "2026-03-11")).toBe(
      sitzungsSchluessel("probetal", "Verwaltungsausschuss", "2026-03-11")
    );
  });

  it("schneidet eine Zeitangabe am Datum ab", () => {
    expect(sitzungsSchluessel("melle", "Rat", "2026-05-19T17:00:00+02:00")).toBe(
      sitzungsSchluessel("melle", "Rat", "2026-05-19")
    );
  });

  it("ist null, wenn ein Teil fehlt", () => {
    expect(sitzungsSchluessel("melle", null, "2026-05-19")).toBeNull();
    expect(sitzungsSchluessel("melle", "Rat", null)).toBeNull();
    expect(sitzungsSchluessel(null, "Rat", "2026-05-19")).toBeNull();
  });
});

describe("buildSitzungsLookup", () => {
  it("findet die Sitzung über Gremium und Tag", () => {
    const l = buildSitzungsLookup([sitzung()]);
    expect(l.get("musterstadt|rat der stadt musterstadt|2026-05-19")).toBe("musterstadt:9100296");
  });

  it("nimmt NUR Sitzungen mit erfasster Tagesordnung auf", () => {
    // Der Termin verspricht die Tagesordnung. Eine Sitzung, von der der
    // Ratsmonitor nur PDFs kennt, löst dieses Versprechen nicht ein — dann
    // bleibt der Termin unverlinkt, so wie bei einer gar nicht erfassten.
    const nurDokumente = buildSitzungsLookup([sitzung({ tops: [] })]);
    expect(nurDokumente.size).toBe(0);
    expect(buildSitzungsLookup([sitzung({ tops: undefined })]).size).toBe(0);

    const mitTagesordnung = buildSitzungsLookup([sitzung({ dokumente: [], tops: [TOP] })]);
    expect(mitTagesordnung.size).toBe(1);
  });

  it("verwirft zwei Sitzungen desselben Gremiums am selben Tag", () => {
    // Dann sagt der Name nicht, welche gemeint ist — dieselbe Regel wie bei der
    // TOP-Verknüpfung und der Termin-Auflösung: bei Mehrdeutigkeit kein Treffer.
    const l = buildSitzungsLookup([
      sitzung({ id: "melle:1", slug: "melle", gremium: "Rat", sitzungsdatum: "2026-05-19" }),
      sitzung({ id: "melle:2", slug: "melle", gremium: "Rat", sitzungsdatum: "2026-05-19" }),
    ]);
    expect(l.size).toBe(0);
  });

  it("trennt die Kommunen", () => {
    // "Rat" und "Verwaltungsausschuss" heißen in fast jeder Kommune gleich.
    const l = buildSitzungsLookup([
      sitzung({ id: "melle:1", slug: "melle", gremium: "Rat", sitzungsdatum: "2026-05-19" }),
      sitzung({ id: "bohmte:1", slug: "bohmte", gremium: "Rat", sitzungsdatum: "2026-05-19" }),
    ]);
    expect(l.get("melle|rat|2026-05-19")).toBe("melle:1");
    expect(l.get("bohmte|rat|2026-05-19")).toBe("bohmte:1");
  });

  it("überspringt Sitzungen ohne Gremium, Tag oder Id", () => {
    const l = buildSitzungsLookup([
      sitzung({ gremium: null }),
      sitzung({ sitzungsdatum: null }),
      sitzung({ id: "" }),
    ]);
    expect(l.size).toBe(0);
  });
});

describe("sitzungsTermineFuer", () => {
  const lookup = buildSitzungsLookup([sitzung()]);

  it("gibt nur die Treffer DIESER Vorlage heraus", () => {
    // Die Detailseite bekommt keinen Index, sondern die paar aufgelösten
    // Schritte ihrer einen Vorlage — als Objekt, weil eine Map die RSC-Grenze
    // nicht überlebt.
    expect(
      sitzungsTermineFuer(lookup, "musterstadt", [
        { gremium: "Rat der Stadt Musterstadt", sitzungsdatum: "2026-05-19" },
        { gremium: "Verwaltungsausschuss", sitzungsdatum: null },
        { gremium: "Kulturausschuss", sitzungsdatum: "2026-03-11" },
      ])
    ).toEqual({ "musterstadt|rat der stadt musterstadt|2026-05-19": "musterstadt:9100296" });
  });

  it("ist leer ohne Beratungsfolge", () => {
    expect(sitzungsTermineFuer(lookup, "musterstadt", undefined)).toEqual({});
  });

  it("passt zum Schlüssel, den die Anzeige nachschlägt", () => {
    // Der Round-Trip ist der Punkt: Server projiziert, Client baut die Map
    // daraus neu — beide Seiten müssen denselben Schlüssel bilden.
    const b = { gremium: "Rat der Stadt Musterstadt", sitzungsdatum: "2026-05-19" };
    const klein = new Map(Object.entries(sitzungsTermineFuer(lookup, "musterstadt", [b])));
    expect(sitzungPfadFuerBeratung(klein, "musterstadt", b)).toBe("/sitzung/musterstadt/9100296");
  });
});

describe("sitzungPfadFuerBeratung", () => {
  const lookup = buildSitzungsLookup([sitzung()]);

  it("führt vom Beratungsschritt auf die Sitzungsseite", () => {
    expect(
      sitzungPfadFuerBeratung(lookup, "musterstadt", {
        gremium: "Rat der Stadt Musterstadt",
        sitzungsdatum: "2026-05-19",
      })
    ).toBe("/sitzung/musterstadt/9100296");
  });

  it("ist null ohne Termin", () => {
    // Ein undatierter Schritt hat nichts zu verlinken — bei Musterstadts
    // nichtöffentlichem Verwaltungsausschuss ist das der Normalfall.
    expect(
      sitzungPfadFuerBeratung(lookup, "musterstadt", {
        gremium: "Verwaltungsausschuss",
        sitzungsdatum: null,
      })
    ).toBeNull();
  });

  it("ist null, wenn die Sitzung nicht erfasst ist", () => {
    // Der Sitzungs-Index kennt nur Sitzungen mit erfasstem Dokument plus die
    // künftigen aus dem Kalender-Job. Das Datum bleibt dann schlichter Text.
    expect(
      sitzungPfadFuerBeratung(lookup, "musterstadt", {
        gremium: "Rat der Stadt Musterstadt",
        sitzungsdatum: "2025-11-04",
      })
    ).toBeNull();
  });

  it("verlinkt nie über die Kommunengrenze", () => {
    expect(
      sitzungPfadFuerBeratung(lookup, "melle", {
        gremium: "Rat der Stadt Musterstadt",
        sitzungsdatum: "2026-05-19",
      })
    ).toBeNull();
  });
});

describe("buildSitzungenIndex: alle Sitzungen, auch ohne Tagesordnung", () => {
  const key = sitzungsSchluessel("musterstadt", "Rat der Stadt Musterstadt", "2026-05-19")!;

  it("nimmt eine Sitzung ohne erfasste Tagesordnung auf", () => {
    const index = buildSitzungenIndex([sitzung({ tops: undefined })]);
    expect(index.get(key)?.id).toBe("musterstadt:9100296");
  });

  it("lässt zwei Sitzungen desselben Gremiums am selben Tag ganz heraus", () => {
    const index = buildSitzungenIndex([sitzung(), sitzung({ id: "musterstadt:9100333" })]);
    expect(index.has(key)).toBe(false);
  });

  it("zählt dieselbe Sitzung zweimal (Archiv und Aktuell) als einen Treffer", () => {
    const index = buildSitzungenIndex([sitzung(), sitzung()]);
    expect(index.get(key)?.id).toBe("musterstadt:9100296");
  });

  it("überspringt Sitzungen ohne Gremium oder Datum", () => {
    const index = buildSitzungenIndex([sitzung({ gremium: null }), sitzung({ sitzungsdatum: null })]);
    expect(index.size).toBe(0);
  });
});
