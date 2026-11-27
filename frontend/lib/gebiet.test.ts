import { describe, it, expect } from "vitest";
import { applyRegion, facettenImGebiet } from "./regionen";
import {
  applyGebiet,
  auswahlStand,
  gebietsKommunen,
  istImGebietAuswahl,
  kommuneZustandAuswahl,
  linkAusserhalbGebiet,
  materialisiereGebiet,
  migriereHiddenZuGebiet,
  nachrueckerKommunen,
  nurKommuneAuswahl,
  staedteWort,
  toggleGemeindeAuswahl,
  toggleKommuneAuswahl,
} from "./gebiet";
import { gemeindeSchluessel } from "./preferences";

// Miniatur-Landschaft: eine gewöhnliche Stadt, eine Samtgemeinde mit drei
// Mitgliedern (SG-Ebene zuerst, wie membersOf sie liefert) und eine zweite Stadt.
const LINDENTAL = "Samtgemeinde Lindental";
const LINDENTAL_MITGLIEDER = ["Samtgemeinde Lindental", "Eichendorf", "Probehain"];

const KOMMUNEN = [
  { top: "Melle", mitglieder: [] as string[] },
  { top: LINDENTAL, mitglieder: LINDENTAL_MITGLIEDER },
  { top: "Musterstadt", mitglieder: [] as string[] },
];

const ALLE_TOPS = KOMMUNEN.map((k) => k.top);
const mitgliederVon = (top: string) =>
  KOMMUNEN.find((k) => k.top === top)?.mitglieder ?? [];

const g = (...eintraege: string[]) => new Set(eintraege);

describe("migriereHiddenZuGebiet", () => {
  it("liefert null, wenn nie etwas ausgeblendet wurde", () => {
    // "nie gewählt" muss von "bewusst alle gewählt" unterscheidbar bleiben —
    // sonst kann der Nachrück-Hinweis nie greifen.
    expect(migriereHiddenZuGebiet([], KOMMUNEN)).toBeNull();
  });

  it("nimmt ausgeblendete Top-Facetten aus dem Gebiet", () => {
    expect(migriereHiddenZuGebiet(["Melle"], KOMMUNEN)).toEqual([LINDENTAL, "Musterstadt"]);
  });

  it("liefert eine leere Auswahl, wenn alles ausgeblendet war", () => {
    const hidden = ["Melle", LINDENTAL, "Musterstadt"];
    expect(migriereHiddenZuGebiet(hidden, KOMMUNEN)).toEqual([]);
  });

  it("löst eine teilweise ausgeblendete Samtgemeinde in Gemeinde-Schlüssel auf", () => {
    const hidden = [gemeindeSchluessel("Probehain")];
    expect(migriereHiddenZuGebiet(hidden, KOMMUNEN)).toEqual([
      "Melle",
      gemeindeSchluessel("Samtgemeinde Lindental"),
      gemeindeSchluessel("Eichendorf"),
      "Musterstadt",
    ]);
  });

  it("lässt eine komplett per Gemeinden ausgeblendete Samtgemeinde ganz weg", () => {
    const hidden = LINDENTAL_MITGLIEDER.map(gemeindeSchluessel);
    expect(migriereHiddenZuGebiet(hidden, KOMMUNEN)).toEqual(["Melle", "Musterstadt"]);
  });

  it("ignoriert Gemeinde-Ausnahmen einer ohnehin ausgeblendeten Samtgemeinde", () => {
    const hidden = [LINDENTAL, gemeindeSchluessel("Probehain")];
    expect(migriereHiddenZuGebiet(hidden, KOMMUNEN)).toEqual(["Melle", "Musterstadt"]);
  });

  it("ignoriert Ausblendungen unbekannter Kommunen", () => {
    expect(migriereHiddenZuGebiet(["Kiel"], KOMMUNEN)).toEqual(ALLE_TOPS);
  });
});

describe("istImGebietAuswahl", () => {
  it("lässt bei null alles durch", () => {
    expect(istImGebietAuswahl("Melle", null, null)).toBe(true);
    expect(istImGebietAuswahl(LINDENTAL, "Probehain", null)).toBe(true);
  });

  it("lässt bei leerer Auswahl nichts durch", () => {
    expect(istImGebietAuswahl("Melle", null, g())).toBe(false);
  });

  it("erkennt die gewählte Top-Facette", () => {
    expect(istImGebietAuswahl("Melle", null, g("Melle"))).toBe(true);
    expect(istImGebietAuswahl("Musterstadt", null, g("Melle"))).toBe(false);
  });

  it("erkennt eine einzeln gewählte Mitgliedsgemeinde", () => {
    const gebiet = g(gemeindeSchluessel("Probehain"));
    expect(istImGebietAuswahl(LINDENTAL, "Probehain", gebiet)).toBe(true);
    expect(istImGebietAuswahl(LINDENTAL, "Eichendorf", gebiet)).toBe(false);
  });

  it("nimmt bei gewählter Samtgemeinde alle Mitglieder mit", () => {
    expect(istImGebietAuswahl(LINDENTAL, "Eichendorf", g(LINDENTAL))).toBe(true);
  });
});

describe("applyGebiet", () => {
  type Rec = { top: string; gem: string | null };
  const daten: Rec[] = [
    { top: "Melle", gem: null },
    { top: LINDENTAL, gem: "Probehain" },
    { top: LINDENTAL, gem: "Eichendorf" },
  ];
  const topOf = (r: Rec) => r.top;
  const gemOf = (r: Rec) => r.gem;

  it("gibt bei null die identische Referenz zurück", () => {
    expect(applyGebiet(daten, null, topOf, gemOf)).toBe(daten);
  });

  it("filtert auf die Auswahl", () => {
    const out = applyGebiet(daten, g(gemeindeSchluessel("Probehain")), topOf, gemOf);
    expect(out).toEqual([{ top: LINDENTAL, gem: "Probehain" }]);
  });

  it("liefert bei leerer Auswahl nichts", () => {
    expect(applyGebiet(daten, g(), topOf, gemOf)).toEqual([]);
  });
});

describe("kommuneZustandAuswahl", () => {
  it("meldet bei null alles als an", () => {
    expect(kommuneZustandAuswahl(LINDENTAL, LINDENTAL_MITGLIEDER, null)).toBe("an");
  });

  it("meldet die gewählte Top-Facette als an", () => {
    expect(kommuneZustandAuswahl("Melle", [], g("Melle"))).toBe("an");
  });

  it("meldet eine nicht gewählte Kommune als aus", () => {
    expect(kommuneZustandAuswahl("Melle", [], g("Musterstadt"))).toBe("aus");
  });

  it("meldet einzelne gewählte Mitglieder als teilweise", () => {
    const gebiet = g(gemeindeSchluessel("Probehain"));
    expect(kommuneZustandAuswahl(LINDENTAL, LINDENTAL_MITGLIEDER, gebiet)).toBe("teilweise");
  });

  it("meldet alle einzeln gewählten Mitglieder als an", () => {
    const gebiet = g(...LINDENTAL_MITGLIEDER.map(gemeindeSchluessel));
    expect(kommuneZustandAuswahl(LINDENTAL, LINDENTAL_MITGLIEDER, gebiet)).toBe("an");
  });
});

describe("toggleKommuneAuswahl", () => {
  it("schaltet eine gewählte Kommune ab", () => {
    expect([...toggleKommuneAuswahl(g("Melle", "Musterstadt"), "Melle", [])]).toEqual([
      "Musterstadt",
    ]);
  });

  it("schaltet eine abgewählte Kommune an", () => {
    expect([...toggleKommuneAuswahl(g("Musterstadt"), "Melle", [])]).toEqual([
      "Musterstadt",
      "Melle",
    ]);
  });

  it("stellt aus einem teilweisen Zustand die ganze Samtgemeinde her", () => {
    // Vergebende Richtung: ein Klick auf eine teilweise gewählte Samtgemeinde
    // wählt sie ganz — sonst käme sie heimlich ohne die abgewählten Gemeinden
    // zurück und niemand sähe, warum dort Dokumente fehlen.
    const vorher = g(gemeindeSchluessel("Probehain"));
    const nachher = toggleKommuneAuswahl(vorher, LINDENTAL, LINDENTAL_MITGLIEDER);
    expect([...nachher]).toEqual([LINDENTAL]);
  });

  it("räumt beim Abschalten auch die Gemeinde-Schlüssel weg", () => {
    const vorher = g(LINDENTAL, gemeindeSchluessel("Probehain"));
    const nachher = toggleKommuneAuswahl(vorher, LINDENTAL, LINDENTAL_MITGLIEDER);
    expect([...nachher]).toEqual([]);
  });

  it("ist an→aus→an die Identität", () => {
    const start = g("Melle", "Musterstadt");
    const einmal = toggleKommuneAuswahl(start, "Melle", []);
    const zweimal = toggleKommuneAuswahl(einmal, "Melle", []);
    expect([...zweimal].sort()).toEqual([...start].sort());
  });
});

describe("nurKommuneAuswahl", () => {
  // Der häufigste Wunsch in der Gebiets-Wahl (PostHog, 2026-09-29): „nur
  // Kommune X". Vorher hieß das: je Gruppe „alle abwählen", dann anhaken.
  it("lässt genau diese Kommune übrig, alle anderen sind aus", () => {
    const nachher = nurKommuneAuswahl("Melle");
    expect(kommuneZustandAuswahl("Melle", [], nachher)).toBe("an");
    expect(kommuneZustandAuswahl("Musterstadt", [], nachher)).toBe("aus");
    expect(kommuneZustandAuswahl(LINDENTAL, LINDENTAL_MITGLIEDER, nachher)).toBe("aus");
  });

  it("wählt eine Samtgemeinde GANZ, samt ihrer Mitglieder", () => {
    // Gleiche Semantik wie toggleKommuneAuswahl beim Anschalten: die ganze
    // Kommune, keine übrig gebliebenen Einzel-Schlüssel.
    const nachher = nurKommuneAuswahl(LINDENTAL);
    expect([...nachher]).toEqual([LINDENTAL]);
    expect(istImGebietAuswahl(LINDENTAL, "Probehain", nachher)).toBe(true);
    expect(istImGebietAuswahl("Melle", null, nachher)).toBe(false);
  });
});

describe("auswahlStand", () => {
  // Trägt den globalen „Keine"-Chip und den Hinweis am Fuß der Gebiets-Wahl:
  // ein leeres Gebiet darf nicht still aussehen wie ein gefülltes.
  it("unterscheidet „nie gewählt“ von „bewusst leer“", () => {
    expect(auswahlStand(null, ALLE_TOPS, mitgliederVon)).toBe("nie-gewaehlt");
    expect(auswahlStand(g(), ALLE_TOPS, mitgliederVon)).toBe("leer");
  });

  it("zählt eine einzeln gewählte Mitgliedsgemeinde als Auswahl", () => {
    const gebiet = g(gemeindeSchluessel("Probehain"));
    expect(auswahlStand(gebiet, ALLE_TOPS, mitgliederVon)).toBe("gewaehlt");
  });

  it("nennt ein Gebiet leer, dessen Einträge im aktiven Gebiet nichts treffen", () => {
    // Ein Rest aus einer anderen Landkarte zeigt hier keine einzige Kommune;
    // „gewählt" wäre gelogen, die Ansichten dahinter stehen leer da.
    expect(auswahlStand(g("Lindenstadt"), ALLE_TOPS, mitgliederVon)).toBe("leer");
  });
});

describe("toggleGemeindeAuswahl", () => {
  const kontext = { samtgemeinde: LINDENTAL, mitglieder: LINDENTAL_MITGLIEDER };

  it("wählt eine einzelne Gemeinde an und wieder ab", () => {
    const an = toggleGemeindeAuswahl(g(), "Probehain", kontext);
    expect([...an]).toEqual([gemeindeSchluessel("Probehain")]);
    const aus = toggleGemeindeAuswahl(an, "Probehain", kontext);
    expect([...aus]).toEqual([]);
  });

  it("löst die ganz gewählte Samtgemeinde in die anderen Gemeinden auf", () => {
    // Ohne diesen Fall klickte man das Häkchen ab und sichtbar passierte nichts,
    // weil die Auswahl der Samtgemeinde weiterhin alles einschließt.
    const nachher = toggleGemeindeAuswahl(g(LINDENTAL, "Melle"), "Probehain", kontext);
    expect([...nachher].sort()).toEqual(
      [
        "Melle",
        gemeindeSchluessel("Samtgemeinde Lindental"),
        gemeindeSchluessel("Eichendorf"),
      ].sort()
    );
  });

  it("kommt ohne Kontext aus", () => {
    expect([...toggleGemeindeAuswahl(g(), "Probehain")]).toEqual([
      gemeindeSchluessel("Probehain"),
    ]);
  });
});

describe("materialisiereGebiet", () => {
  it("macht aus null die volle Liste", () => {
    expect([...materialisiereGebiet(null, ALLE_TOPS)]).toEqual(ALLE_TOPS);
  });

  it("lässt eine vorhandene Auswahl unverändert", () => {
    expect([...materialisiereGebiet(g("Melle"), ALLE_TOPS)]).toEqual(["Melle"]);
  });

  it("lässt die leere Auswahl leer", () => {
    expect([...materialisiereGebiet(g(), ALLE_TOPS)]).toEqual([]);
  });
});

describe("gebietsKommunen", () => {
  it("liefert bei null alle Kommunen", () => {
    expect(gebietsKommunen(null, ALLE_TOPS, mitgliederVon)).toEqual(ALLE_TOPS);
  });

  it("liefert nur die nicht abgewählten Kommunen", () => {
    const gebiet = g("Melle", gemeindeSchluessel("Probehain"));
    expect(gebietsKommunen(gebiet, ALLE_TOPS, mitgliederVon)).toEqual(["Melle", LINDENTAL]);
  });
});

describe("linkAusserhalbGebiet", () => {
  it("meldet einen Link mit fremder Kommune", () => {
    expect(linkAusserhalbGebiet(g("Melle"), ["Musterstadt"], mitgliederVon)).toBe(true);
  });

  it("meldet einen Link innerhalb des Gebiets nicht", () => {
    expect(linkAusserhalbGebiet(g("Melle"), ["Melle"], mitgliederVon)).toBe(false);
  });

  it("meldet ohne Link nichts", () => {
    expect(linkAusserhalbGebiet(g("Melle"), [], mitgliederVon)).toBe(false);
  });

  it("meldet bei gebiet null nichts", () => {
    expect(linkAusserhalbGebiet(null, ["Musterstadt"], mitgliederVon)).toBe(false);
  });

  it("erkennt eine teilweise gewählte Samtgemeinde als im Gebiet", () => {
    const gebiet = g(gemeindeSchluessel("Probehain"));
    expect(linkAusserhalbGebiet(gebiet, [LINDENTAL], mitgliederVon)).toBe(false);
  });
});

describe("nachrueckerKommunen", () => {
  it("meldet ohne gespeicherten Stand nichts", () => {
    // Bestandsprofil ohne das Feld — sonst gäbe es am ersten Tag 18 falsche Hinweise.
    expect(nachrueckerKommunen(ALLE_TOPS, [])).toEqual([]);
  });

  it("meldet neu erfasste Kommunen", () => {
    expect(nachrueckerKommunen(ALLE_TOPS, ["Melle", "Musterstadt"])).toEqual([LINDENTAL]);
  });

  it("meldet nichts, wenn der Stand aktuell ist", () => {
    expect(nachrueckerKommunen(ALLE_TOPS, ALLE_TOPS)).toEqual([]);
  });

  it("meldet weggefallene Kommunen nicht als Nachrücker", () => {
    expect(nachrueckerKommunen(["Melle"], ["Melle", "Kiel"])).toEqual([]);
  });
});

describe("staedteWort", () => {
  it("nennt die Auswahl-Ebene beim Namen, statt sie pauschal Kommunen zu nennen", () => {
    // Der sichtbare Widerspruch: im Explorer-Kopf standen 20 Kommunen, in der
    // Spalte darunter 14 Einträge — beide als „Kommunen" beschriftet. Es sind
    // aber zwei verschiedene Ebenen: 14 Städte und Samtgemeinden, und 20
    // Kommunen darin.
    expect(staedteWort(24)).toBe("Städte und Samtgemeinden");
  });

  it("beugt nach „von“ mit, damit die Zeile deutsch bleibt", () => {
    expect(staedteWort(24, "dativ")).toBe("Städten und Samtgemeinden");
  });

  it("bleibt bei einer einzigen im Singular", () => {
    expect(staedteWort(1)).toBe("Stadt oder Samtgemeinde");
    expect(staedteWort(1, "dativ")).toBe("Stadt oder Samtgemeinde");
  });
});

// ---------------------------------------------------------------------------
// Zusammenspiel mit der Gebietsgrenze (lib/regionen)
// ---------------------------------------------------------------------------

describe("Gebietsgrenze und Kommunen-Auswahl greifen ineinander", () => {
  const daten = [
    { facet: "Melle" },
    { facet: "Bramsche" },
    { facet: "Gemeinde Sylt" },
    { facet: "Amt Landschaft Sylt" },
  ];
  const facetOf = (d: { facet: string }) => d.facet;

  it("zeigt bei „nie gewählt“ alles des eigenen Gebiets und nichts sonst", () => {
    // Genau der Fall, den eine vorab materialisierte Menge nicht könnte: `null`
    // heißt „alle Kommunen des Gebiets", auch die morgen erst erfassten.
    const imGebiet = applyRegion(daten, "osnabrueck", facetOf);
    expect(applyGebiet(imGebiet, null, facetOf).map(facetOf)).toEqual([
      "Melle",
      "Bramsche",
    ]);
  });

  it("lässt eine Auswahl aus einem fremden Gebiet ins Leere laufen", () => {
    const imGebiet = applyRegion(daten, "osnabrueck", facetOf);
    expect(applyGebiet(imGebiet, new Set(["Gemeinde Sylt"]), facetOf)).toEqual([]);
  });
});

describe("nachrueckerKommunen im aktiven Gebiet", () => {
  it("meldet einem Osnabrücker Redakteur keine einzige SH-Kommune", () => {
    // Der Tag, an dem Nordfriesland angeschlossen wird: neue Top-Facetten
    // stehen im Index. Ohne die Gebietsgrenze stünden sie alle im Band „Neu
    // erfasst: … ins Gebiet aufnehmen?" — an der falschen Adresse.
    const bestand = ["Melle", "Bramsche"];
    const neu = [...bestand, "Gemeinde Sylt", "Amt Landschaft Sylt", "Beispielhausen"];
    expect(
      nachrueckerKommunen(facettenImGebiet(neu, "osnabrueck"), bestand)
    ).toEqual(["Beispielhausen"]);
  });

  it("meldet umgekehrt einem SH-Redakteur nur seine eigenen", () => {
    expect(
      nachrueckerKommunen(
        facettenImGebiet(["Melle", "Gemeinde Sylt", "Amt Landschaft Sylt"], "sh"),
        ["Gemeinde Sylt"]
      )
    ).toEqual(["Amt Landschaft Sylt"]);
  });
});
