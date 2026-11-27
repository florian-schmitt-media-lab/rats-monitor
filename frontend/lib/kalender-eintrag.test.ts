import { describe, it, expect } from "vitest";
import {
  baueKalenderEintrag,
  dauerMinuten,
  eingabeAusAnstehender,
  eingabeAusSitzung,
  istAnstehend,
  kalenderTermineAusIndex,
  kalenderTermineFuerVorlage,
  type KalenderEingabe,
} from "./kalender-eintrag";
import type { Sitzung, SitzungsTop } from "./sitzungen";
import { buildSitzungenIndex, sitzungsSchluessel } from "./sitzungs-lookup";

const BASIS = "https://rm.example";

function eingabe(over: Partial<KalenderEingabe> = {}): KalenderEingabe {
  return {
    sitzungId: "melle:4711",
    gremium: "Bauausschuss",
    kommune: "Melle",
    datum: "2026-10-05",
    uhrzeit: "18:00",
    ort: "Ratssaal, Markt 22, 49324 Melle",
    oeffentlich: 1,
    ...over,
  };
}

/** Baut den Eintrag und liest einen Parameter der Google-URL zurück. */
function param(e: KalenderEingabe, name: string, authuser?: string): string | null {
  const eintrag = baueKalenderEintrag(e, { basisUrl: BASIS, authuser });
  if (!eintrag) throw new Error("kein Eintrag");
  return new URL(eintrag.url).searchParams.get(name);
}

describe("dauerMinuten: Rat 3 Stunden, alles andere 2", () => {
  it.each([
    "Rat",
    "Gemeinderat",
    "Samtgemeinderat",
    "Stadtrat",
    "Stadtrat Bersenbrück",
    "Gemeinderat Berge",
    "Rat der Stadt Musterstadt",
    "Sitzung des Rates der Stadt Musterstadt",
    "Rat der Gemeinde Bad Essen",
    "Rat Gemeinde Bohmte",
    "Rat der Stadt Probetal, 4/2026",
    "Gemeinderat, konstituierende Sitzung",
    "Kreistag des Landkreises Aurich",
    "Sitzung des Kreistages des Landkreises Osnabrück",
    // Schleswig-Holstein (Ämter auf Sylt und um Kleeau): dort heißt der Rat so.
    "Gemeindevertretung Distelau",
    "Stadtvertretung Kleeau",
  ])("%s dauert 180 Minuten", (gremium) => {
    expect(dauerMinuten(gremium)).toBe(180);
  });

  it.each([
    "Ortsrat Wellingholzhausen",
    "Ortsbeirat Archsum",
    "Seniorenbeirat",
    "Behindertenbeirat",
    "Ältestenrat",
    "Präventionsrat",
    "Aufsichtsrat GEW Wilhelmshaven GmbH",
    "Jugendbeirat",
    "Bauausschuss",
    "Ausschuss für Stadtentwicklung",
    "Verwaltungsausschuss, 5/2026",
    "Ratsausschuss für Finanzen",
    "",
  ])("%s dauert 120 Minuten", (gremium) => {
    expect(dauerMinuten(gremium)).toBe(120);
  });

  it("ohne Gremium 120 Minuten", () => {
    expect(dauerMinuten(null)).toBe(120);
  });
});

describe("baueKalenderEintrag: Zeitraum", () => {
  it("beginnt zur Uhrzeit und dauert beim Ausschuss 2 Stunden", () => {
    expect(param(eingabe(), "dates")).toBe("20261005T180000/20261005T200000");
  });

  it("dauert bei einer Ratssitzung 3 Stunden", () => {
    expect(param(eingabe({ gremium: "Rat der Stadt Melle" }), "dates")).toBe(
      "20261005T180000/20261005T210000"
    );
  });

  it("rollt das Ende über Mitternacht und über den Jahreswechsel", () => {
    expect(param(eingabe({ datum: "2026-09-30", uhrzeit: "23:00" }), "dates")).toBe(
      "20260930T230000/20261001T010000"
    );
    expect(
      param(eingabe({ gremium: "Rat", datum: "2026-12-31", uhrzeit: "23:30" }), "dates")
    ).toBe("20261231T233000/20270101T023000");
  });

  // Die Zeiten sind Wanduhr-Zeiten in Berlin (so stehen sie im Index); die
  // Zeitzone gibt `ctz` an, umgerechnet wird nie. Am Tag der Zeitumstellung
  // bleibt 19:00 deshalb 19:00.
  it("schreibt Ortszeit ohne Z und nennt die Zeitzone, auch am Umstellungstag", () => {
    expect(param(eingabe({ datum: "2026-10-25", uhrzeit: "19:00" }), "dates")).toBe(
      "20261025T190000/20261025T210000"
    );
    expect(param(eingabe(), "ctz")).toBe("Europe/Berlin");
  });

  it("macht ohne Uhrzeit einen ganztägigen Termin, statt eine zu erfinden", () => {
    expect(param(eingabe({ uhrzeit: null }), "dates")).toBe("20261005/20261006");
    expect(param(eingabe({ datum: "2026-10-31", uhrzeit: null }), "dates")).toBe(
      "20261031/20261101"
    );
  });

  it("polstert eine Uhrzeit ohne führende Null", () => {
    expect(param(eingabe({ uhrzeit: "7:30" }), "dates")).toBe(
      "20261005T073000/20261005T093000"
    );
  });

  it("nimmt eine kaputte Uhrzeit als unbekannt", () => {
    expect(param(eingabe({ uhrzeit: "25:99" }), "dates")).toBe("20261005/20261006");
  });

  it("baut ohne gültiges Datum keinen Eintrag", () => {
    expect(baueKalenderEintrag(eingabe({ datum: "heute" }), { basisUrl: BASIS })).toBeNull();
    expect(baueKalenderEintrag(eingabe({ datum: "" }), { basisUrl: BASIS })).toBeNull();
  });
});

describe("baueKalenderEintrag: Titel", () => {
  const titel = (over: Partial<KalenderEingabe>) => param(eingabe(over), "text");

  it("hängt die Kommune an, wo der Gremiumsname sie nicht nennt", () => {
    expect(titel({ gremium: "Rat", kommune: "Bad Essen" })).toBe("Rat (Bad Essen)");
    expect(titel({ gremium: "Samtgemeinderat", kommune: "Samtgemeinde Lindental" })).toBe(
      "Samtgemeinderat (Samtgemeinde Lindental)"
    );
  });

  it("nennt die Kommune nicht doppelt", () => {
    expect(titel({ gremium: "Rat der Gemeinde Bad Essen", kommune: "Bad Essen" })).toBe(
      "Rat der Gemeinde Bad Essen"
    );
    expect(titel({ gremium: "Rat der Stadt Musterstadt", kommune: "musterstadt" })).toBe(
      "Rat der Stadt Musterstadt"
    );
  });

  it("markiert eine nichtöffentliche Sitzung, schweigt bei unbekanntem Status", () => {
    expect(titel({ oeffentlich: 0 })).toBe("Bauausschuss (Melle), nichtöffentlich");
    expect(titel({ oeffentlich: null })).toBe("Bauausschuss (Melle)");
  });

  it("nennt auf der Vorlagenseite die Vorlage und ihren Tagesordnungspunkt", () => {
    const vorlage = {
      id: "melle:9",
      betreff: "Sanierung der Grundschule",
      vorlagennummer: "2026/123",
      topNummer: "Ö 5.",
    };
    expect(titel({ vorlage })).toBe(
      "Bauausschuss (Melle): Sanierung der Grundschule (TOP Ö 5)"
    );
    expect(titel({ vorlage: { ...vorlage, topNummer: null } })).toBe(
      "Bauausschuss (Melle): Sanierung der Grundschule"
    );
    expect(titel({ vorlage: { ...vorlage, betreff: null } })).toBe(
      "Bauausschuss (Melle): Vorlage 2026/123 (TOP Ö 5)"
    );
  });

  it("kürzt einen überlangen Titel sichtbar an einer Wortgrenze", () => {
    const betreff = "Bebauungsplan Nr. 42 Am Erlengrund ".repeat(8).trim();
    const t = titel({
      vorlage: { id: "melle:9", betreff, vorlagennummer: null, topNummer: null },
    })!;
    expect(t.length).toBeLessThanOrEqual(141);
    expect(t.endsWith("…")).toBe(true);
    expect(t.endsWith(" …")).toBe(false);
  });
});

describe("baueKalenderEintrag: Ort und Konto", () => {
  it("setzt den Ort nur, wo einer bekannt ist", () => {
    expect(param(eingabe(), "location")).toBe("Ratssaal, Markt 22, 49324 Melle");
    expect(param(eingabe({ ort: null }), "location")).toBeNull();
  });

  it("wählt das angemeldete Konto über authuser", () => {
    expect(param(eingabe(), "authuser", "a.b@redaktion.example")).toBe("a.b@redaktion.example");
    expect(param(eingabe(), "authuser")).toBeNull();
  });

  it("kodiert Leerzeichen als %20, nicht als +", () => {
    const e = baueKalenderEintrag(eingabe(), { basisUrl: BASIS })!;
    expect(e.url.startsWith("https://calendar.google.com/calendar/render?action=TEMPLATE&")).toBe(true);
    expect(e.url).toContain("Ratssaal%2C%20Markt");
    expect(e.url).not.toContain("+");
  });
});

describe("baueKalenderEintrag: Beschreibung", () => {
  const text = (over: Partial<KalenderEingabe> = {}) =>
    baueKalenderEintrag(eingabe(over), { basisUrl: BASIS })!.beschreibung;
  const tops = (n: number, betreff = "Punkt") =>
    Array.from({ length: n }, (_, i) => ({ nummer: `Ö ${i + 1}`, betreff: `${betreff} ${i + 1}` }));

  it("verlinkt die Sitzung im Ratsmonitor", () => {
    expect(text()).toContain("https://rm.example/sitzung/melle/4711");
  });

  it("stellt nichtöffentlich und fehlende Uhrzeit an den Anfang", () => {
    expect(text({ oeffentlich: 0 }).split("\n")[0]).toBe("Nichtöffentliche Sitzung.");
    expect(text({ uhrzeit: null }).split("\n")[0]).toBe(
      "Uhrzeit noch nicht bekannt, deshalb ganztägig eingetragen."
    );
    expect(text()).not.toContain("Nichtöffentlich");
    expect(text()).not.toContain("Uhrzeit noch nicht bekannt");
  });

  it("sagt, dass das Ende geschätzt ist, wo eine Uhrzeit steht", () => {
    expect(text()).toContain("Ende geschätzt");
    expect(text({ uhrzeit: null })).not.toContain("Ende geschätzt");
  });

  it("übernimmt die Vorschau ohne Markdown-Sternchen", () => {
    const t = text({ vorschau: "Es geht um **freies WLAN** im Rathaus." });
    expect(t).toContain("Worum es geht:\nEs geht um freies WLAN im Rathaus.");
    expect(t).not.toContain("**");
  });

  it("kürzt eine überlange Vorschau sichtbar", () => {
    const t = text({ vorschau: "Wort ".repeat(400) });
    const zeile = t.split("\n").find((z) => z.startsWith("Wort"))!;
    expect(zeile.length).toBeLessThanOrEqual(702);
    expect(zeile.endsWith("…")).toBe(true);
  });

  it("listet die Tagesordnung mit Stand", () => {
    const t = text({ tops: tops(2), topsStand: "2026-09-15" });
    expect(t).toContain("Tagesordnung, Stand 15.09.2026:\nÖ 1 Punkt 1\nÖ 2 Punkt 2");
    expect(text({ tops: tops(1) })).toContain("Tagesordnung:\nÖ 1 Punkt 1");
    expect(text({ tops: [{ nummer: null, betreff: null }] })).toContain(
      "Tagesordnung:\n(ohne Betreff)"
    );
  });

  it("nennt ohne Liste nur die Zahl der Punkte, bei null Punkten nichts", () => {
    expect(text({ topsAnzahl: 12, topsStand: "2026-09-15" })).toContain(
      "Tagesordnung: 12 Punkte, Stand 15.09.2026, vollständig im Ratsmonitor"
    );
    expect(text({ topsAnzahl: 1 })).toContain("Tagesordnung: 1 Punkt, vollständig im Ratsmonitor");
    expect(text({ topsAnzahl: 0 })).not.toContain("Tagesordnung");
    expect(text()).not.toContain("Tagesordnung");
  });

  it("verlinkt die Einladung", () => {
    expect(text({ einladungUrl: "https://storage.example/e.pdf" })).toContain(
      "Einladung (PDF): https://storage.example/e.pdf"
    );
  });

  it("verlinkt auf der Vorlagenseite zusätzlich die Vorlage", () => {
    const t = text({
      vorlage: { id: "melle:9", betreff: "Grundschule", vorlagennummer: "2026/123", topNummer: "5" },
    });
    expect(t).toContain("Vorlage 2026/123: Grundschule\nhttps://rm.example/vorlage/melle/9");
  });

  it("kappt eine lange Tagesordnung, bis die URL passt, und sagt es", () => {
    const lang = tops(64, "Bebauungsplan Nr. 17 „Östlich der Feldstraße“, Änderung und Ergänzung");
    const e = baueKalenderEintrag(
      eingabe({ tops: lang, vorschau: "Übersicht ".repeat(150), einladungUrl: "https://s.example/e.pdf" }),
      { basisUrl: BASIS, authuser: "a.b@redaktion.example" }
    )!;
    expect(e.url.length).toBeLessThanOrEqual(6000);
    const gezeigt = e.beschreibung.split("\n").filter((z) => z.startsWith("Ö ")).length;
    expect(gezeigt).toBeGreaterThanOrEqual(10);
    expect(gezeigt).toBeLessThan(64);
    expect(e.beschreibung).toContain(
      `… und ${64 - gezeigt} weitere Punkte, vollständig im Ratsmonitor`
    );
    // Die Links hinter der Liste gehen beim Kappen nicht verloren.
    expect(e.beschreibung).toContain("Einladung (PDF): https://s.example/e.pdf");
  });

  it("kappt eine kurze Tagesordnung nicht", () => {
    expect(text({ tops: tops(10) })).not.toContain("weitere Punkte");
  });
});

function top(over: Partial<SitzungsTop>): SitzungsTop {
  return {
    nummer: null,
    betreff: null,
    oeffentlich: null,
    reihenfolge: 0,
    vorlage_source_id: null,
    vorlagennummer: null,
    vorlage_id: null,
    beschlussart: null,
    bemerkung: null,
    ...over,
  };
}

function sitzung(over: Partial<Sitzung> = {}): Sitzung {
  return {
    id: "melle:4711",
    slug: "melle",
    stadt: "Melle",
    kommune: "Melle",
    gremium: "Bauausschuss",
    sitzungsdatum: "2026-10-05",
    uhrzeit: "18:00",
    ort: "Ratssaal",
    oeffentlich: 1,
    detail_url: "https://ris.example/4711",
    tops_stand: "2026-09-15",
    tops: [
      top({ nummer: "Ö 10", betreff: "Zehn", reihenfolge: 1, vorlage_id: "melle:9" }),
      top({ nummer: "Ö 2", betreff: "Zwei", reihenfolge: 0 }),
    ],
    dokumente: [
      { doktyp: "protokoll", label: null, status: null, freigabedatum: null, url: "https://s/p.pdf" },
      { doktyp: "einladung", label: null, status: null, freigabedatum: null, url: "https://s/e.pdf" },
    ],
    ...over,
  };
}

describe("istAnstehend", () => {
  it("zählt heute und später, nicht gestern", () => {
    expect(istAnstehend("2026-09-23", "2026-09-23")).toBe(true);
    expect(istAnstehend("2026-09-24", "2026-09-23")).toBe(true);
    expect(istAnstehend("2026-09-22", "2026-09-23")).toBe(false);
    expect(istAnstehend(null, "2026-09-23")).toBe(false);
  });
});

describe("eingabeAusSitzung", () => {
  it("übernimmt Termin, Tagesordnung in Quell-Reihenfolge und Einladung", () => {
    expect(eingabeAusSitzung(sitzung(), "Vorschau")).toEqual({
      sitzungId: "melle:4711",
      gremium: "Bauausschuss",
      kommune: "Melle",
      datum: "2026-10-05",
      uhrzeit: "18:00",
      ort: "Ratssaal",
      oeffentlich: 1,
      vorschau: "Vorschau",
      tops: [
        { nummer: "Ö 2", betreff: "Zwei" },
        { nummer: "Ö 10", betreff: "Zehn" },
      ],
      topsStand: "2026-09-15",
      einladungUrl: "https://s/e.pdf",
    });
  });

  it("fällt auf die Stadt zurück und lässt Fehlendes leer", () => {
    const e = eingabeAusSitzung(
      sitzung({ kommune: null, gremium: null, uhrzeit: undefined, ort: undefined, tops: undefined, dokumente: undefined }),
      null
    )!;
    expect(e.kommune).toBe("Melle");
    expect(e.gremium).toBe("Sitzung");
    expect(e.uhrzeit).toBeNull();
    expect(e.ort).toBeNull();
    expect(e.tops).toEqual([]);
    expect(e.einladungUrl).toBeNull();
  });

  it("gibt ohne Datum nichts", () => {
    expect(eingabeAusSitzung(sitzung({ sitzungsdatum: null }), null)).toBeNull();
  });
});

describe("eingabeAusAnstehender", () => {
  it("bildet die Zeile der Startseite ab, mit der Zahl statt der Liste", () => {
    expect(
      eingabeAusAnstehender({
        id: "melle:4711",
        gremium: "Rat",
        kommune: "Melle",
        stadtFacet: "Melle",
        gemeindeFacet: null,
        datum: "2026-10-05",
        uhrzeit: null,
        unterlagen: "Tagesordnung liegt vor",
        hatUnterlagen: true,
        vorschau: "V",
        ort: "Ratssaal",
        oeffentlich: 0,
        topsAnzahl: 12,
        topsStand: "2026-09-15",
      })
    ).toEqual({
      sitzungId: "melle:4711",
      gremium: "Rat",
      kommune: "Melle",
      datum: "2026-10-05",
      uhrzeit: null,
      ort: "Ratssaal",
      oeffentlich: 0,
      vorschau: "V",
      topsAnzahl: 12,
      topsStand: "2026-09-15",
    });
  });
});

describe("kalenderTermineFuerVorlage", () => {
  const vorlage = (beratungen: { gremium: string | null; sitzungsdatum: string | null }[]) => ({
    id: "melle:9",
    slug: "melle",
    betreff: "Grundschule",
    vorlagennummer: "2026/123",
    beratungen,
  });
  const schluessel = sitzungsSchluessel("melle", "Bauausschuss", "2026-10-05")!;

  it("liefert je anstehender Beratung den Termin samt Vorlage und TOP", () => {
    const termine = kalenderTermineFuerVorlage({
      sitzungen: [sitzung()],
      vorlage: vorlage([{ gremium: "Bauausschuss", sitzungsdatum: "2026-10-05" }]),
      vorschauen: { "melle:4711": "Vorschau" },
      heuteIso: "2026-09-23",
    });
    expect(Object.keys(termine)).toEqual([schluessel]);
    expect(termine[schluessel].vorlage).toEqual({
      id: "melle:9",
      betreff: "Grundschule",
      vorlagennummer: "2026/123",
      topNummer: "Ö 10",
    });
    expect(termine[schluessel].vorschau).toBe("Vorschau");
    expect(termine[schluessel].ort).toBe("Ratssaal");
  });

  it("kennt auch Sitzungen ohne erfasste Tagesordnung", () => {
    const termine = kalenderTermineFuerVorlage({
      sitzungen: [sitzung({ tops: undefined })],
      vorlage: vorlage([{ gremium: "Bauausschuss", sitzungsdatum: "2026-10-05" }]),
      vorschauen: {},
      heuteIso: "2026-09-23",
    });
    expect(termine[schluessel].vorlage?.topNummer).toBeNull();
  });

  it("lässt vergangene, unbekannte und mehrdeutige Termine weg", () => {
    const b = [{ gremium: "Bauausschuss", sitzungsdatum: "2026-10-05" }];
    const args = { vorschauen: {}, heuteIso: "2026-09-23" };
    expect(
      kalenderTermineFuerVorlage({ ...args, sitzungen: [sitzung()], vorlage: vorlage(b), heuteIso: "2026-10-06" })
    ).toEqual({});
    expect(kalenderTermineFuerVorlage({ ...args, sitzungen: [], vorlage: vorlage(b) })).toEqual({});
    expect(
      kalenderTermineFuerVorlage({
        ...args,
        sitzungen: [sitzung(), sitzung({ id: "melle:4712" })],
        vorlage: vorlage(b),
      })
    ).toEqual({});
  });

  it("nennt keinen TOP, wenn die Vorlage unter zwei Nummern steht", () => {
    const termine = kalenderTermineFuerVorlage({
      sitzungen: [
        sitzung({
          tops: [
            top({ nummer: "Ö 5", vorlage_id: "melle:9", reihenfolge: 0 }),
            top({ nummer: "N 2", vorlage_id: "melle:9", reihenfolge: 1 }),
          ],
        }),
      ],
      vorlage: vorlage([{ gremium: "Bauausschuss", sitzungsdatum: "2026-10-05" }]),
      vorschauen: {},
      heuteIso: "2026-09-23",
    });
    expect(termine[schluessel].vorlage?.topNummer).toBeNull();
  });
});

describe("kalenderTermineAusIndex: derselbe Termin aus dem Index (Explorer)", () => {
  const vorlage = {
    id: "melle:9",
    slug: "melle",
    betreff: "Grundschule",
    vorlagennummer: "2026/123",
    beratungen: [{ gremium: "Bauausschuss", sitzungsdatum: "2026-10-05" }],
  };
  const schluessel = sitzungsSchluessel("melle", "Bauausschuss", "2026-10-05")!;

  it("liefert den Termin samt TOP ohne Vorschau", () => {
    const termine = kalenderTermineAusIndex({
      index: buildSitzungenIndex([sitzung()]),
      vorlage,
      heuteIso: "2026-09-23",
    });
    expect(termine[schluessel].sitzungId).toBe("melle:4711");
    expect(termine[schluessel].vorlage?.topNummer).toBe("Ö 10");
    expect(termine[schluessel].vorschau).toBeNull();
  });

  it("lässt vergangene und mehrdeutige Termine weg", () => {
    const vergangen = kalenderTermineAusIndex({
      index: buildSitzungenIndex([sitzung()]),
      vorlage,
      heuteIso: "2026-10-06",
    });
    const mehrdeutig = kalenderTermineAusIndex({
      index: buildSitzungenIndex([sitzung(), sitzung({ id: "melle:4712" })]),
      vorlage,
      heuteIso: "2026-09-23",
    });
    expect(vergangen).toEqual({});
    expect(mehrdeutig).toEqual({});
  });
});
