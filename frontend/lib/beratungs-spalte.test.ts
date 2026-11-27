import { describe, it, expect } from "vitest";
import {
  baueStationen,
  alleOhneTermin,
  kappeAnlagen,
  kappeKette,
  kompaktZeile,
  mehrAnlagenText,
  mehrStationenText,
  type KettenZeile,
} from "./beratungs-spalte";
import { buildGremiumLookup, type Gremium } from "./gremien";
import type { Beratung } from "./explorer-data";
import type { KalenderEingabe } from "./kalender-eintrag";
import { sitzungsSchluessel } from "./sitzungs-lookup";

const HEUTE = "2026-10-14";

function gremium(id: string, name: string): Gremium {
  return { id, name, art: null, detail_url: null, vorsitz: null, mitglieder: [], fraktionen: {} };
}

const LOOKUP = buildGremiumLookup([
  gremium("talheide:1", "Ausschuss für Soziales"),
  gremium("talheide:2", "Gemeindevertretung Erlenhof"),
  // Zweimal derselbe Name in verschiedenen Mitgliedsgemeinden: ohne Kommune
  // an der Vorlage nicht zuzuordnen.
  { ...gremium("talheide:3", "Finanzausschuss"), kommune: "Gemeinde Erlenhof" },
  { ...gremium("talheide:4", "Finanzausschuss"), kommune: "Gemeinde Erlenfeld" },
]);

function termin(gremium: string, datum: string): KalenderEingabe {
  return {
    sitzungId: "talheide:77",
    gremium,
    kommune: "Erlenhof",
    datum,
    uhrzeit: "19:30",
    ort: "Dörpshus",
    oeffentlich: 1,
  };
}

function b(gremium: string, sitzungsdatum: string | null, over: Partial<Beratung> = {}): Beratung {
  return { gremium, sitzungsdatum, status: null, beschluss: null, oeffentlich: null, ...over };
}

function stationen(
  beratungen: Beratung[],
  kalenderTermine?: Record<string, KalenderEingabe>,
  zurueckgezogen = false,
) {
  return baueStationen({
    vorlage: { slug: "talheide", stadt: "Amt Talheide", kommune: null },
    beratungen,
    heuteIso: HEUTE,
    lookup: LOOKUP,
    kalenderTermine,
    zurueckgezogen,
  });
}

/** Kalendertermine unter dem Schlüssel, unter dem die Station sie sucht. */
function termine(...e: KalenderEingabe[]): Record<string, KalenderEingabe> {
  return Object.fromEntries(e.map((x) => [sitzungsSchluessel("talheide", x.gremium, x.datum)!, x]));
}

describe("baueStationen: Zustand je Station", () => {
  it("vergangen ist erledigt, die früheste künftige ist die nächste, spätere sind künftig", () => {
    const s = stationen([
      b("Ausschuss für Soziales", "2026-09-29"),
      b("Gemeindevertretung Erlenhof", "2026-12-01"),
      b("Gemeindevertretung Erlenhof", "2026-11-25"),
    ]);
    expect(s.map((x) => [x.beratung.sitzungsdatum, x.zustand])).toEqual([
      ["2026-09-29", "erledigt"],
      ["2026-11-25", "naechst"],
      ["2026-12-01", "kuenftig"],
    ]);
  });

  it("eine Sitzung heute zählt als nächster Termin", () => {
    expect(stationen([b("Gemeindevertretung Erlenhof", HEUTE)])[0].zustand).toBe("naechst");
  });

  it("ohne Datum ist die Station offen und behält ihren Platz", () => {
    const s = stationen([
      b("Ausschuss für Soziales", "2026-09-29"),
      b("Gemeindevertretung Erlenhof", null),
    ]);
    expect(s.map((x) => x.zustand)).toEqual(["erledigt", "offen"]);
  });
});

describe("baueStationen: Ergebnis und Rückzug", () => {
  it("trägt das RIS-Ergebnis nur aus der Allowlist, Freitext bleibt ohne Ergebnis", () => {
    const s = stationen([
      b("Ausschuss für Soziales", "2026-06-09", { beschluss: "ungeändert beschlossen" }),
      b("Gemeindevertretung Erlenhof", "2026-06-29", { beschluss: "Beschluss (PDF)" }),
    ]);
    expect(s.map((x) => x.ergebnis)).toEqual(["angenommen", null]);
  });

  it("nach „zurückgezogen“ ist jede spätere Station still, auch eine künftige", () => {
    const s = stationen([
      b("Ausschuss für Soziales", "2026-06-09", { beschluss: "zurückgezogen" }),
      b("Gemeindevertretung Erlenhof", null),
      b("Gemeindevertretung Erlenhof", "2026-11-25"),
    ]);
    expect(s.map((x) => x.zustand)).toEqual(["erledigt", "still", "still"]);
  });
});

describe("baueStationen: Gremium und Kalender", () => {
  it("ordnet das Gremium nur bei eindeutigem Namen zu", () => {
    const s = stationen([b("Ausschuss für Soziales", "2026-09-29"), b("Finanzausschuss", null)]);
    expect(s.map((x) => x.gremium?.id ?? null)).toEqual(["talheide:1", null]);
  });

  it("trägt den Kalendertermin nur an künftigen Stationen", () => {
    const s = stationen(
      [b("Ausschuss für Soziales", "2026-09-29"), b("Gemeindevertretung Erlenhof", "2026-11-25")],
      termine(termin("Ausschuss für Soziales", "2026-09-29"), termin("Gemeindevertretung Erlenhof", "2026-11-25")),
    );
    expect(s.map((x) => x.kalender?.datum ?? null)).toEqual([null, "2026-11-25"]);
  });
});

describe("baueStationen: das eine Abo je Karte", () => {
  it("künftiger Termin mit bekannter Sitzung bekommt das Sitzungs-Abo", () => {
    const s = stationen(
      [b("Ausschuss für Soziales", "2026-09-29"), b("Gemeindevertretung Erlenhof", "2026-11-25")],
      termine(termin("Gemeindevertretung Erlenhof", "2026-11-25")),
    );
    expect(s.map((x) => x.abo?.typ ?? null)).toEqual([null, "sitzung"]);
    expect(s[1].abo).toEqual({
      typ: "sitzung",
      gremium: {
        slug: "talheide",
        stadt: "Amt Talheide",
        id: "talheide:2",
        name: "Gemeindevertretung Erlenhof",
        kommune: null,
      },
      sitzung: { id: "talheide:77", sitzungsdatum: "2026-11-25", uhrzeit: "19:30", ort: "Dörpshus" },
    });
  });

  it("künftiger Termin ohne bekannte Sitzung bekommt das Gremien-Abo", () => {
    const s = stationen([b("Gemeindevertretung Erlenhof", "2026-11-25")]);
    expect(s[0].abo?.typ).toBe("gremium");
  });

  it("ohne Termin trägt nur die erste offene Station das Gremien-Abo", () => {
    const s = stationen([
      b("Ausschuss für Soziales", null),
      b("Gemeindevertretung Erlenhof", null),
    ]);
    expect(s.map((x) => x.abo?.typ ?? null)).toEqual(["gremium", null]);
  });

  it("der nächste Termin geht einer früheren offenen Station vor", () => {
    const s = stationen([
      b("Ausschuss für Soziales", null),
      b("Gemeindevertretung Erlenhof", "2026-11-25"),
    ]);
    expect(s.map((x) => x.abo?.typ ?? null)).toEqual([null, "gremium"]);
  });

  it("kein Abo, wenn das Gremium nicht eindeutig ist, alles erledigt ist oder zurückgezogen wurde", () => {
    expect(stationen([b("Finanzausschuss", null)])[0].abo).toBeNull();
    expect(stationen([b("Ausschuss für Soziales", "2026-09-29")])[0].abo).toBeNull();
    const rueckzug = stationen([
      b("Ausschuss für Soziales", "2026-06-09", { beschluss: "zurückgezogen" }),
      b("Gemeindevertretung Erlenhof", null),
    ]);
    expect(rueckzug.map((x) => x.abo)).toEqual([null, null]);
  });
});

/** Die Kette als lesbare Kurzform: Datum bzw. Gremium je Station, „+N“ je Sammelzeile. */
function kurz(zeilen: KettenZeile[]): string[] {
  return zeilen.map((z) =>
    z.art === "mehr" ? `+${z.anzahl}` : z.station.beratung.sitzungsdatum ?? z.station.beratung.gremium!,
  );
}

describe("kappeKette: lange Ketten", () => {
  const sechs = [
    b("Ausschuss für Soziales", "2026-06-01"),
    b("Ausschuss für Soziales", "2026-07-01"),
    b("Ausschuss für Soziales", "2026-08-01"),
    b("Gemeindevertretung Erlenhof", "2026-11-25"),
    b("Gemeindevertretung Erlenhof", "2026-12-10"),
    b("Gemeindevertretung Erlenhof", null),
  ];

  it("zeigt bis vier Stationen alles", () => {
    const vier = stationen(sechs.slice(0, 4));
    expect(kurz(kappeKette(vier, false))).toEqual(["2026-06-01", "2026-07-01", "2026-08-01", "2026-11-25"]);
  });

  it("ab fünf bleiben letzte erledigte, nächster Termin und Entscheidung, der Rest steht an seiner Stelle als Sammelzeile", () => {
    expect(kurz(kappeKette(stationen(sechs), false))).toEqual([
      "+2",
      "2026-08-01",
      "2026-11-25",
      "+1",
      "Gemeindevertretung Erlenhof",
    ]);
  });

  it("aufgeklappt zeigt sie alles", () => {
    expect(kappeKette(stationen(sechs), true)).toHaveLength(6);
  });
});

describe("kappeAnlagen", () => {
  const anlagen = (n: number) => Array.from({ length: n }, (_, i) => `A${i + 1}`);

  it("zeigt bis drei Anlagen alle", () => {
    expect(kappeAnlagen(anlagen(3), false)).toEqual({ sichtbar: ["A1", "A2", "A3"], versteckt: 0 });
  });

  it("ab vier stehen drei da, der Rest wird gezählt; aufgeklappt alle", () => {
    expect(kappeAnlagen(anlagen(5), false)).toEqual({ sichtbar: ["A1", "A2", "A3"], versteckt: 2 });
    expect(kappeAnlagen(anlagen(5), true).sichtbar).toHaveLength(5);
  });
});

describe("Sammelzeilen-Texte", () => {
  it("unterscheidet Einzahl und Mehrzahl", () => {
    expect(mehrStationenText(1)).toBe("+1 weitere Station");
    expect(mehrStationenText(2)).toBe("+2 weitere Stationen");
    expect(mehrAnlagenText(1)).toBe("+1 weitere Anlage");
    expect(mehrAnlagenText(4)).toBe("+4 weitere Anlagen");
  });
});

describe("kompaktZeile: die eine Zeile der schmalen Karte", () => {
  it("nennt den nächsten Termin und zählt, was dahinter steckt", () => {
    const k = kompaktZeile(
      stationen([b("Ausschuss für Soziales", "2026-09-29"), b("Gemeindevertretung Erlenhof", "2026-11-25")]),
      0,
    );
    expect(k.art).toBe("naechst");
    expect(k.station?.beratung.sitzungsdatum).toBe("2026-11-25");
    expect(k.unterzeile).toBe("2 Stationen");
    expect(k.statisch).toBe(false);
  });

  it("sonst die letzte erledigte Station", () => {
    const k = kompaktZeile(
      stationen([
        b("Ausschuss für Soziales", "2026-06-09", { beschluss: "zurückgezogen" }),
        b("Gemeindevertretung Erlenhof", null),
      ]),
      2,
    );
    expect(k.art).toBe("erledigt");
    expect(k.station?.beratung.gremium).toBe("Ausschuss für Soziales");
    expect(k.unterzeile).toBe("2 Stationen · 2 Anlagen");
  });

  it("ohne jeden Termin heißt sie offen", () => {
    const k = kompaktZeile(stationen([b("Ausschuss für Soziales", null), b("Gemeindevertretung Erlenhof", null)]), 1);
    expect(k.art).toBe("offen");
    expect(k.station).toBeNull();
    expect(k.unterzeile).toBe("2 Stationen · 1 Anlage");
  });

  it("eine Station ohne Anlage hat nichts zum Aufklappen", () => {
    const k = kompaktZeile(stationen([b("Ausschuss für Soziales", "2026-06-18")]), 0);
    expect(k.unterzeile).toBe("");
    expect(k.statisch).toBe(true);
  });

  it("nur Anlagen: die Zeile zählt sie", () => {
    const k = kompaktZeile([], 2);
    expect(k.art).toBe("anlagen");
    expect(k.unterzeile).toBe("2 Anlagen");
    expect(k.statisch).toBe(false);
  });
});

describe("alleOhneTermin", () => {
  it("nur wenn es Stationen gibt und keine einen Termin trägt", () => {
    expect(alleOhneTermin(stationen([b("Ausschuss für Soziales", null), b("Gemeindevertretung Erlenhof", null)]))).toBe(true);
    expect(alleOhneTermin(stationen([b("Ausschuss für Soziales", null), b("Gemeindevertretung Erlenhof", "2026-11-25")]))).toBe(false);
    expect(alleOhneTermin([])).toBe(false);
  });
});

describe("baueStationen: nach einem Rückzug gibt es nichts mehr zu abonnieren", () => {
  it("die zurückgezogene Station selbst ist erledigt, auch ohne Datum oder mit künftigem Datum", () => {
    const ohneDatum = stationen([
      b("Ausschuss für Soziales", null, { beschluss: "zurückgezogen" }),
      b("Gemeindevertretung Erlenhof", null),
    ]);
    expect(ohneDatum.map((x) => [x.zustand, x.abo])).toEqual([
      ["erledigt", null],
      ["still", null],
    ]);
    const kuenftig = stationen(
      [b("Gemeindevertretung Erlenhof", "2026-11-25", { beschluss: "zurückgezogen" })],
      termine(termin("Gemeindevertretung Erlenhof", "2026-11-25")),
    );
    expect(kuenftig.map((x) => [x.zustand, x.abo, x.kalender])).toEqual([["erledigt", null, null]]);
  });

  it("ist die ganze Vorlage laut Beschluss-Status zurückgezogen, bietet keine Station ein Abo an", () => {
    const s = stationen([b("Gemeindevertretung Erlenhof", null)], undefined, true);
    expect(s[0].abo).toBeNull();
  });
});
