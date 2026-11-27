import { describe, it, expect } from "vitest";
import {
  normalizeGremiumName,
  buildGremiumLookup,
  matchGremium,
  fraktionEntries,
  groupMitgliederByFraktion,
  beratungenIncludeGremium,
  countVorlagenPerGremium,
  istAufgeloest,
  fuehrtKeineFraktionen,
  fotosFuerMitglieder,
  mitgliederAusschnitt,
  type FraktionsGruppe,
  type Gremium,
} from "./gremien";

describe("normalizeGremiumName", () => {
  it("lowercases and collapses whitespace", () => {
    expect(normalizeGremiumName("  Rat   der  Stadt  Melle ")).toBe(
      "rat der stadt melle"
    );
  });
});

const RAT: Gremium = {
  id: "melle:1",
  name: "Rat der Stadt Melle",
  art: "Rat",
  detail_url: null,
  vorsitz: "Gerhard Boßmann",
  mitglieder: [],
  fraktionen: { CDU: 14, SPD: 13 },
};
const VA: Gremium = {
  id: "melle:2",
  name: "Verwaltungsausschuss",
  art: "Verwaltungsausschuss",
  detail_url: null,
  vorsitz: null,
  mitglieder: [],
  fraktionen: {},
};

describe("matchGremium", () => {
  it("matches a Beratungsfolge gremium name to the canonical Gremium", () => {
    const lookup = buildGremiumLookup([RAT, VA]);
    expect(matchGremium(lookup, "Rat der Stadt Melle")?.id).toBe("melle:1");
  });

  it("matches despite differing whitespace/case", () => {
    const lookup = buildGremiumLookup([RAT, VA]);
    expect(matchGremium(lookup, "  rat der stadt  MELLE ")?.id).toBe("melle:1");
  });

  it("returns null for a combined meeting that is no single Gremium", () => {
    const lookup = buildGremiumLookup([RAT, VA]);
    expect(
      matchGremium(lookup, "Gemeinsame Sitzung des Rats und des Verwaltungsausschusses")
    ).toBeNull();
  });

  it("returns null for empty / missing names", () => {
    const lookup = buildGremiumLookup([RAT, VA]);
    expect(matchGremium(lookup, "")).toBeNull();
    expect(matchGremium(lookup, null)).toBeNull();
  });
});

// Die Sitzungsquelle schreibt den Gremiumsnamen anders als die Stammdaten.
// Alle Zeichenketten hier stehen so im Bestand (gemessen 2026-08-24).
describe("matchGremium bei abweichender Namensform", () => {
  const lookup = buildGremiumLookup(
    [
      "Schul- und Kulturausschuss",
      "Rat der Stadt Probetal",
      "Bauausschuss",
      "Umweltausschuss",
    ].map((name) => ({ ...RAT, id: name, name })),
  );

  it("findet trotz angehaengtem Sitzungszaehler", () => {
    expect(matchGremium(lookup, "Schul- und Kulturausschuss, 4/2026")?.name).toBe(
      "Schul- und Kulturausschuss",
    );
    expect(matchGremium(lookup, "Rat der Stadt Probetal, 3/2026")?.name).toBe(
      "Rat der Stadt Probetal",
    );
  });

  it("loest Praefix 'Sitzung des/der' samt Genitiv auf", () => {
    const l = buildGremiumLookup(
      [
        "Rat der Stadt Musterstadt",
        "Kreisausschuss",
        "Schul- und Sportausschuss",
        "Arbeitskreis Wege, Plätze, Grünflächen",
        "Zweckverbandsversammlung",
        "Kreistag des Landkreises Osnabrück",
      ].map((name) => ({ ...RAT, id: name, name })),
    );
    expect(matchGremium(l, "Sitzung des Rates der Stadt Musterstadt")?.name).toBe(
      "Rat der Stadt Musterstadt",
    );
    expect(matchGremium(l, "Sitzung des Kreisausschusses")?.name).toBe("Kreisausschuss");
    // Der Genitiv sitzt am DRITTEN Wort — eine Regel auf dem ersten Wort scheitert.
    expect(matchGremium(l, "Sitzung des Schul- und Sportausschusses")?.name).toBe(
      "Schul- und Sportausschuss",
    );
    // Kommas im Namen duerfen die Aufloesung nicht stoeren.
    expect(
      matchGremium(l, "Sitzung des Arbeitskreises Wege, Plätze, Grünflächen")?.name,
    ).toBe("Arbeitskreis Wege, Plätze, Grünflächen");
    // Praefix ohne Artikel.
    expect(matchGremium(l, "Sitzung Zweckverbandsversammlung")?.name).toBe(
      "Zweckverbandsversammlung",
    );
    // Zweites "des" gehoert zum Namen und bleibt stehen.
    expect(matchGremium(l, "Sitzung des Kreistages des Landkreises Osnabrück")?.name).toBe(
      "Kreistag des Landkreises Osnabrück",
    );
  });

  it("streift einen Klammerzusatz am Ende ab", () => {
    const l = buildGremiumLookup(
      [
        "Ausschuss für Finanzen und Beteiligungen",
        "Rat der Stadt Musterstadt",
        "Fachbereich Finanzen (alt)",
      ].map((name) => ({ ...RAT, id: name, name })),
    );
    expect(
      matchGremium(l, "Sitzung des Ausschusses für Finanzen und Beteiligungen (12)")?.name,
    ).toBe("Ausschuss für Finanzen und Beteiligungen");
    expect(
      matchGremium(l, "Sitzung des Rates der Stadt Musterstadt (Konstit. Sitzung)")?.name,
    ).toBe("Rat der Stadt Musterstadt");
    // Ein Name, der die Klammer wirklich traegt, gewinnt vor der Abstreif-Regel.
    expect(matchGremium(l, "Fachbereich Finanzen (alt)")?.name).toBe("Fachbereich Finanzen (alt)");
  });

  it("behandelt ein alleinstehendes & wie ein fehlendes Wort", () => {
    const l = buildGremiumLookup(
      [
        "Kultur-, Sport- & Sozialausschuss",
        "Beirat Sportpark Mitte GmbH & Co. KG",
        "Gesellschafterversammlung Sportpark Mitte GmbH & Co. KG",
      ].map((name) => ({ ...RAT, id: name, name })),
    );
    expect(matchGremium(l, "Kultur-, Sport-  Sozialausschuss")?.name).toBe(
      "Kultur-, Sport- & Sozialausschuss",
    );
    // Die beiden GmbH-&-Co.-KG-Gremien bleiben zwei verschiedene Schluessel.
    expect(matchGremium(l, "Beirat Sportpark Mitte GmbH & Co. KG")?.name).toBe(
      "Beirat Sportpark Mitte GmbH & Co. KG",
    );
  });

  it("dreht Traeger und Amt um, wie der Index sie fuehrt", () => {
    const l = buildGremiumLookup(
      [
        "Sparkasse Osnabrück - Verwaltungsrat",
        "Landschaftsverband Osnabrücker Land e.V. - Mitgliederversammlung",
        "Verwaltungsrat MaßArbeit kAöR",
      ].map((name) => ({ ...RAT, id: name, name })),
    );
    expect(matchGremium(l, "Sitzung des Verwaltungsrates der Sparkasse Osnabrück")?.name).toBe(
      "Sparkasse Osnabrück - Verwaltungsrat",
    );
    // Auch der TRAEGER steht im Genitiv.
    expect(
      matchGremium(
        l,
        "Sitzung der Mitgliederversammlung des Landschaftsverbandes Osnabrücker Land e.V.",
      )?.name,
    ).toBe("Landschaftsverband Osnabrücker Land e.V. - Mitgliederversammlung");
    // Derselbe Bau ohne Bindestrich.
    expect(matchGremium(l, "Sitzung des Verwaltungsrates der MaßArbeit kAöR")?.name).toBe(
      "Verwaltungsrat MaßArbeit kAöR",
    );
  });

  it("erfindet kein fehlendes s (Tippfehler an der Quelle bleibt ungemappt)", () => {
    const l = buildGremiumLookup(
      [{ ...RAT, id: "x", name: "Tourismusgesellschaft Osnabrücker Land mbH - Aufsichtsrat" }],
    );
    expect(
      matchGremium(l, "Sitzung des Aufsichtrates der Tourismusgesellschaft Osnabrücker Land mbH"),
    ).toBeNull();
  });

  it("laesst eine gemeinsame Sitzung zweier Gremien ungemappt", () => {
    // Darf NICHT auf den Bauausschuss allein fallen — die Sitzung gehoert beiden.
    expect(matchGremium(lookup, "Bauausschuss, Umweltausschuss")).toBeNull();
  });

  // Diese Faelle bleiben mit Absicht ungemappt: sie kaemen nur ueber eine
  // unscharfe Suche zustande, und die faende ein anderes, echtes Gremium.
  it("faellt nie auf ein aehnlich benanntes anderes Gremium", () => {
    const l = buildGremiumLookup(
      ["Samtgemeinderat", "Jugendforum", "Gemeinderat"].map((name) => ({
        ...RAT,
        id: name,
        name,
      })),
    );
    // "Gemeinderat" ist nicht der "Samtgemeinderat" — hier gibt es beide.
    expect(matchGremium(l, "Gemeinderat")?.name).toBe("Gemeinderat");
    // Jugendbeirat ist ein anderes Gremium als das Jugendforum.
    expect(matchGremium(l, "Jugendbeirat")).toBeNull();
    // Zusatz hinter dem Komma: bleibt ungemappt, solange keine Komma-Regel
    // existiert — die faende bei "Bauausschuss, Umweltausschuss" das Falsche.
    expect(matchGremium(l, "Gemeinderat, konstituierende Sitzung")).toBeNull();
    // Gar keine Gremiumssitzung.
    expect(
      matchGremium(l, "Veranstaltung: Tag der Deutschen Einheit/Festvortrag Friedensgespräche"),
    ).toBeNull();
  });
});

describe("fraktionEntries", () => {
  it("returns fraktionen sorted by size descending", () => {
    const g: Gremium = { ...RAT, fraktionen: { SPD: 13, CDU: 14, FDP: 3 } };
    expect(fraktionEntries(g)).toEqual([
      ["CDU", 14],
      ["SPD", 13],
      ["FDP", 3],
    ]);
  });

  it("breaks ties alphabetically", () => {
    const g: Gremium = { ...RAT, fraktionen: { SPD: 5, CDU: 5 } };
    expect(fraktionEntries(g)).toEqual([
      ["CDU", 5],
      ["SPD", 5],
    ]);
  });
});

describe("groupMitgliederByFraktion", () => {
  const g: Gremium = {
    ...RAT,
    mitglieder: [
      { name: "A", fraktion: "CDU", rolle: "Vorsitzender" },
      { name: "B", fraktion: "CDU", rolle: "Ratsmitglied" },
      { name: "C", fraktion: "SPD", rolle: "Ratsmitglied" },
      { name: "D", fraktion: null, rolle: "Oberbürgermeisterin" },
    ],
  };

  it("groups members by fraktion preserving member order", () => {
    const groups = groupMitgliederByFraktion(g);
    expect(groups.map((x) => x.fraktion)).toEqual(["CDU", "SPD", null]);
    expect(groups[0].mitglieder.map((m) => m.name)).toEqual(["A", "B"]);
  });

  it("puts members without a fraktion last", () => {
    const groups = groupMitgliederByFraktion(g);
    expect(groups[groups.length - 1].fraktion).toBeNull();
    expect(groups[groups.length - 1].mitglieder[0].name).toBe("D");
  });

  // Musterstadt fuehrt die Angabe teils als Literal "ohne Fraktion", teils als
  // null — ohne Zusammenfassung stehen zwei gleich beschriftete Ueberschriften
  // direkt untereinander (17 Sitzungen im Bestand).
  it("fasst das Literal 'ohne Fraktion' mit den fraktionslosen zusammen", () => {
    const groups = groupMitgliederByFraktion({
      ...RAT,
      mitglieder: [
        { name: "A", fraktion: "CDU", rolle: null },
        { name: "B", fraktion: "ohne Fraktion", rolle: null },
        { name: "C", fraktion: null, rolle: null },
      ],
    });
    expect(groups.map((x) => x.fraktion)).toEqual(["CDU", null]);
    expect(groups[1].mitglieder.map((m) => m.name)).toEqual(["B", "C"]);
  });
});

describe("mitgliederAusschnitt", () => {
  const gruppen = [
    { fraktion: "CDU", mitglieder: [{ name: "A" }, { name: "B" }, { name: "C" }] },
    { fraktion: "SPD", mitglieder: [{ name: "D" }, { name: "E" }] },
    { fraktion: null, mitglieder: [{ name: "F" }] },
  ] as FraktionsGruppe[];

  it("schneidet quer ueber die Gruppen beim Deckel ab", () => {
    const a = mitgliederAusschnitt(gruppen, false, 4);
    expect(a.gruppen.map((g) => g.mitglieder.map((m) => m.name))).toEqual([
      ["A", "B", "C"],
      ["D"],
    ]);
    expect(a.versteckt).toBe(2);
  });

  it("laesst eine Gruppe ganz weg, statt sie leer zu zeigen", () => {
    const a = mitgliederAusschnitt(gruppen, false, 3);
    expect(a.gruppen.map((g) => g.fraktion)).toEqual(["CDU"]);
  });

  it("gibt aufgeklappt alles zurueck und sagt trotzdem, wie viel wieder verschwindet", () => {
    const a = mitgliederAusschnitt(gruppen, true, 4);
    expect(a.gruppen).toEqual(gruppen);
    expect(a.versteckt).toBe(2);
  });

  it("versteckt nichts, wenn die Liste unter dem Deckel bleibt", () => {
    const a = mitgliederAusschnitt(gruppen, false, 99);
    expect(a.gruppen).toEqual(gruppen);
    expect(a.versteckt).toBe(0);
  });
});

describe("beratungenIncludeGremium", () => {
  it("is true when any Beratungsfolge step runs through the Gremium", () => {
    expect(
      beratungenIncludeGremium(
        ["Verwaltungsausschuss", "Rat der Stadt Melle"],
        RAT
      )
    ).toBe(true);
  });

  it("is false when no step matches the Gremium", () => {
    expect(beratungenIncludeGremium(["Verwaltungsausschuss"], RAT)).toBe(false);
  });

  it("ignores null gremium names in the Beratungsfolge", () => {
    expect(beratungenIncludeGremium([null, "Rat der Stadt Melle"], RAT)).toBe(true);
  });
});

describe("countVorlagenPerGremium", () => {
  it("counts how many Vorlagen run through each gremium (by normalized name)", () => {
    const counts = countVorlagenPerGremium([
      ["Rat der Stadt Melle", "Verwaltungsausschuss"],
      ["Rat der Stadt Melle"],
    ]);
    expect(counts.get("rat der stadt melle")).toBe(2);
    expect(counts.get("verwaltungsausschuss")).toBe(1);
  });

  it("counts a Vorlage only once per gremium even if listed twice", () => {
    const counts = countVorlagenPerGremium([
      ["Verwaltungsausschuss", "verwaltungsausschuss "],
    ]);
    expect(counts.get("verwaltungsausschuss")).toBe(1);
  });

  it("ignores null / empty gremium names", () => {
    const counts = countVorlagenPerGremium([[null, "", "Rat der Stadt Melle"]]);
    expect(counts.get("rat der stadt melle")).toBe(1);
    expect(counts.size).toBe(1);
  });
});

// Gremien ohne laufende Mitglieder: 164 solcher Huelsen stehen im Index, seit
// gremien.json nur noch den Amtsstand zeigt. An der Quelle nachgesehen sind das
// zwei verschiedene Dinge — aufgeloest (Ausschuesse/Fraktionen alter
// Wahlperioden) und schlicht mitgliederlos (Fachbereiche einer Verwaltung, die
// aktuellen Buergerforen). Nur der erste Fall traegt `aufgeloest` (s3gremien).
describe("istAufgeloest", () => {
  it("erkennt das vom Index gesetzte Kennzeichen", () => {
    expect(istAufgeloest({ ...RAT, mitglieder: [], aufgeloest: true })).toBe(true);
  });

  it("haelt ein mitgliederloses Gremium NICHT fuer aufgeloest", () => {
    // "Arbeitskreis Wege, Plätze, Grünflächen" laeuft, fuehrt in
    // OParl aber keine Mitglieder — Verstecken waere hier ein Datenverlust.
    expect(istAufgeloest({ ...RAT, mitglieder: [] })).toBe(false);
  });

  it("ist fuer einen gremien.json-Stand ohne das Feld immer false", () => {
    expect(istAufgeloest(RAT)).toBe(false);
  });
});

describe("buildGremiumLookup bei Namensgleichheit", () => {
  const LEBEND: Gremium = {
    ...RAT,
    id: "musterstadt:gr_9100111",
    name: "Fraktion Die Linke",
    mitglieder: [{ name: "A", fraktion: "Fraktion Die Linke", rolle: "Mitglied" }],
  };
  const AUFGELOEST: Gremium = {
    ...RAT,
    id: "musterstadt:gr_9100074",
    name: "Fraktion Die Linke",
    mitglieder: [],
    aufgeloest: true,
  };

  it("bevorzugt das besetzte Gremium vor seinem aufgeloesten Namensvetter", () => {
    // Sonst entschiede die Reihenfolge im Index, ob im Popover die
    // Mitglieder stehen oder eine leere Huelse.
    expect(matchGremium(buildGremiumLookup([LEBEND, AUFGELOEST]), "Fraktion Die Linke")?.id)
      .toBe("musterstadt:gr_9100111");
    expect(matchGremium(buildGremiumLookup([AUFGELOEST, LEBEND]), "Fraktion Die Linke")?.id)
      .toBe("musterstadt:gr_9100111");
  });

  it("behaelt den aufgeloesten Eintrag, wenn es keinen besetzten gibt", () => {
    expect(matchGremium(buildGremiumLookup([AUFGELOEST]), "Fraktion Die Linke")?.id)
      .toBe("musterstadt:gr_9100074");
  });
});

describe("matchGremium in einem Amtsportal (gleicher Name, andere Gemeinde)", () => {
  // Amt Beispielheide fuehrt 76 von 103 Gremien unter einem mehrfach vergebenen
  // Namen — 13x "Gemeindevertretung", eine je Mitgliedsgemeinde. Ein Join
  // allein ueber den Namen zeigt dort die Besetzung einer FREMDEN Gemeinde.
  const musterkate: Gremium = {
    ...RAT,
    id: "beispielheide:1",
    name: "Gemeindevertretung",
    kommune: "Gemeinde Musterkate",
    mitglieder: [{ name: "Musterkater", fraktion: null, rolle: "Mitglied" }],
  };
  const talort: Gremium = {
    ...RAT,
    id: "beispielheide:2",
    name: "Gemeindevertretung",
    kommune: "Stadt Talort",
    mitglieder: [{ name: "Talorter", fraktion: null, rolle: "Mitglied" }],
  };
  const lookup = buildGremiumLookup([musterkate, talort]);

  it("waehlt das Gremium der Kommune, die die Sitzung nennt", () => {
    expect(matchGremium(lookup, "Gemeindevertretung", "Gemeinde Musterkate")?.id)
      .toBe("beispielheide:1");
    expect(matchGremium(lookup, "Gemeindevertretung", "Stadt Talort")?.id)
      .toBe("beispielheide:2");
  });

  it("liefert ohne Kommune GAR NICHTS statt irgendeines der beiden", () => {
    // Der Kern der Sache: eine falsche Besetzung sieht richtig aus, eine
    // fehlende sieht man. Deshalb hier kein Rueckfall auf „das erste".
    expect(matchGremium(lookup, "Gemeindevertretung")).toBeNull();
  });

  it("liefert nichts, wenn die Kommune zu keinem der Namensvettern passt", () => {
    expect(matchGremium(lookup, "Gemeindevertretung", "Gemeinde Seekamp")).toBeNull();
  });

  it("greift auch ueber eine Schreibvariante des Sitzungstitels", () => {
    expect(matchGremium(lookup, "Sitzung der Gemeindevertretung", "Gemeinde Musterkate")?.id)
      .toBe("beispielheide:1");
  });
});

describe("matchGremium bei EINEM Gremium dieses Namens", () => {
  const amtsausschuss: Gremium = {
    ...RAT,
    id: "beispielheide:9",
    name: "Amtsausschuss",
    kommune: "Amt Beispielheide",
  };
  const lookup = buildGremiumLookup([amtsausschuss]);

  it("gewinnt, solange die Sitzung keine widersprechende Kommune nennt", () => {
    expect(matchGremium(lookup, "Amtsausschuss")?.id).toBe("beispielheide:9");
    expect(matchGremium(lookup, "Amtsausschuss", "Amt Beispielheide")?.id).toBe("beispielheide:9");
  });

  it("wird abgelehnt, wenn beide Seiten eine Kommune nennen und sie sich widersprechen", () => {
    // Sonst zeigte eine Sitzung aus Musterkate die Besetzung des gleichnamigen
    // Gremiums einer anderen Gemeinde, nur weil Musterkates Gremium in den
    // Stammdaten fehlt.
    expect(matchGremium(lookup, "Amtsausschuss", "Gemeinde Musterkate")).toBeNull();
  });

  it("bleibt unberuehrt, wenn das Gremium gar keine Kommune fuehrt", () => {
    // Die 27 Ein-Kommune-Portale aus Niedersachsen: dort gibt es das Feld nicht.
    const ohne = buildGremiumLookup([{ ...RAT, name: "Bauausschuss" }]);
    expect(matchGremium(ohne, "Bauausschuss", "Irgendwo")?.name).toBe("Bauausschuss");
  });
});

describe("fuehrtKeineFraktionen", () => {
  // Hilter a.T.W. fuehrt die Angabe in keinem Gremium (0 von 66 Zeilen). Ohne
  // Kennzeichnung behauptet das Popover fuer alle Mitglieder „Ohne Fraktion" —
  // eine falsche positive Aussage ueber Menschen.
  it("erkennt die gekennzeichnete Kommune", () => {
    expect(fuehrtKeineFraktionen({ ...RAT, fraktionen_im_ris: false })).toBe(true);
  });

  it("gilt NICHT, nur weil ein Gremium keine Fraktionen zaehlt", () => {
    // Der Grenzfall: ein Ortsrat oder Beirat ohne Fraktionsangaben in einer
    // Kommune, die Fraktionen sehr wohl fuehrt.
    expect(fuehrtKeineFraktionen({ ...RAT, fraktionen: {} })).toBe(false);
  });

  it("ist fuer einen gremien.json-Stand ohne das Feld false", () => {
    expect(fuehrtKeineFraktionen(RAT)).toBe(false);
  });
});

describe("fotosFuerMitglieder", () => {
  // Das Foto steht am kanonischen Personen-Eintrag, nicht am Mitglied: der
  // Gremien-Index fuehrt je Zeile nur Name, Fraktion und Rolle. Verbunden wird
  // ueber `person_ref` — genau die Verbindung, die der Seitenspalte der
  // Sitzungsseite fehlte (dort stand `src={null}` fest im Code).
  const INDEX = [
    { canonical_id: "p-aaaaaa", foto: "https://example.test/foto/a.jpg" },
    { canonical_id: "p-bbbbbb", foto: null },
    { canonical_id: "p-cccccc", foto: "https://example.test/foto/c.jpg" },
  ];

  it("verbindet Mitglied und Foto ueber person_ref", () => {
    const karte = fotosFuerMitglieder(
      [{ name: "A", fraktion: "CDU", rolle: null, person_ref: "p-aaaaaa" }],
      INDEX
    );
    expect(karte).toEqual({ "p-aaaaaa": "https://example.test/foto/a.jpg" });
  });

  it("laesst eine Person ohne Foto weg statt einen leeren Wert zu tragen", () => {
    const karte = fotosFuerMitglieder(
      [{ name: "B", fraktion: null, rolle: null, person_ref: "p-bbbbbb" }],
      INDEX
    );
    expect(karte).toEqual({});
  });

  it("uebergeht Mitglieder ohne person_ref", () => {
    // Manche RIS (etwa regisafe) liefern Zeilen ohne Personen-Link; die bleiben bei
    // den Initialen, statt dass ein fremdes Foto danebensteht.
    const karte = fotosFuerMitglieder(
      [{ name: "Ohne Link", fraktion: null, rolle: null, person_ref: null }],
      INDEX
    );
    expect(karte).toEqual({});
  });

  it("schneidet nur die gesuchten Personen aus dem Index", () => {
    // Der Index hat 1.668 Eintraege und geht nie in den Browser — die Karte
    // traegt genau die Mitglieder dieses einen Gremiums (Muster stammAusIndex).
    const karte = fotosFuerMitglieder(
      [
        { name: "A", fraktion: null, rolle: null, person_ref: "p-aaaaaa" },
        { name: "C", fraktion: null, rolle: null, person_ref: "p-cccccc" },
      ],
      INDEX
    );
    expect(Object.keys(karte).sort()).toEqual(["p-aaaaaa", "p-cccccc"]);
  });

  it("ist fuer ein Gremium ohne verlinkte Mitglieder leer", () => {
    expect(fotosFuerMitglieder([], INDEX)).toEqual({});
  });
});
