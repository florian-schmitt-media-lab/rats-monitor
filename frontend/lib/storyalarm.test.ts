import { describe, expect, it } from "vitest";
import {
  KATEGORIEN,
  KI_ETIKETT,
  filterAusUrl,
  filterZuQuery,
  gefundenAm,
  kategorieName,
  signalLabel,
  staerkeWort,
} from "./storyalarm";

describe("Formulierungen aus dem Katalog", () => {
  it("führt die fünf Kategorien in der Reihenfolge des Katalogs", () => {
    expect(KATEGORIEN).toEqual(["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"]);
    expect(kategorieName("geld")).toBe("Geld und Bauprojekte");
    expect(kategorieName("alle")).toBe("Alle Funde");
  });

  it("nennt ein Signal mit seinem Label, ein unbekanntes bleibt lesbar", () => {
    expect(signalLabel("aufsichts_konflikt")).toBe("Aufsichtskonflikt");
    // Ein Signal, das der Katalog (noch) nicht kennt, wird nicht verschluckt.
    expect(signalLabel("neues_signal")).toBe("neues signal");
  });

  it("sagt Stärke, KI-Etikett und Fundtag in Worten", () => {
    expect(staerkeWort("stark")).toBe("stark");
    expect(staerkeWort("mittel")).toBe("mittel");
    expect(KI_ETIKETT).toBe("KI-ausgearbeitet, Zitate geprüft");
    expect(gefundenAm("2026-09-21")).toBe("gefunden am 21.09.2026");
  });
});

describe("Filter in der URL", () => {
  it("liest kat, staerke, gemerkt und signal", () => {
    expect(filterAusUrl("?kat=geld&staerke=stark&gemerkt=1&signal=kostensprung")).toEqual({
      kat: "geld",
      staerke: "stark",
      gemerkt: true,
      signal: "kostensprung",
    });
  });

  it("verwirft unbekannte Werte statt still falsch zu filtern", () => {
    expect(filterAusUrl("?kat=quatsch&staerke=sehr&gemerkt=ja&signal=%3Cx%3E")).toEqual({
      kat: "alle",
      staerke: "alle",
      gemerkt: false,
      signal: null,
    });
  });

  it("schreibt nur, was vom Standard abweicht, in fester Reihenfolge", () => {
    expect(filterZuQuery({ kat: "alle", staerke: "alle", gemerkt: false, signal: null })).toBe("");
    expect(filterZuQuery({ kat: "personen", staerke: "alle", gemerkt: true, signal: null })).toBe(
      "?kat=personen&gemerkt=1",
    );
    // Hin und zurück ergibt denselben Zustand.
    const f = { kat: "geld", staerke: "mittel", gemerkt: false, signal: "eilentscheidung" } as const;
    expect(filterAusUrl(filterZuQuery(f))).toEqual(f);
  });
});

import {
  abdeckungsLeiste,
  abgedeckteGebiete,
  beteiligtenHref,
  istAussortiert,
  istNeu,
  kachelZaehler,
  leerText,
  listeOrdnen,
  neuSeitBesuchSatz,
  pdfHref,
  storyalarmEingerichtet,
  trefferZahl,
  vorlageHref,
  type IndexEintrag,
} from "./storyalarm";

function eintrag(id: string, teil: Partial<IndexEintrag> = {}): IndexEintrag {
  return {
    id,
    slug: "melle",
    gebiet: "osnabrueck",
    kategorie: "geld",
    signale: ["kostensprung"],
    staerke: "stark",
    titel: `Fund ${id}`,
    kurz: "",
    gefunden_am: "2026-09-21",
    bestand: true,
    ...teil,
  };
}

describe("neu seit dem letzten Besuch", () => {
  const besuch = "2026-10-08T15:00:00.000Z";
  it("zählt nur Funde aus dem Nachtlauf, die nach dem Besuchstag gefunden wurden", () => {
    expect(istNeu(eintrag("a", { bestand: false, gefunden_am: "2026-10-09" }), besuch)).toBe(true);
    // Bestand (Testlauf, Rückblick) ist nie „neu“, auch wenn er frisch eingespielt ist.
    expect(istNeu(eintrag("b", { bestand: true, gefunden_am: "2026-10-09" }), besuch)).toBe(false);
    expect(istNeu(eintrag("c", { bestand: false, gefunden_am: "2026-10-08" }), besuch)).toBe(false);
  });

  it("markiert beim ersten Besuch nichts als neu", () => {
    expect(istNeu(eintrag("a", { bestand: false, gefunden_am: "2026-10-09" }), null)).toBe(false);
  });

  it("formuliert den Satz über dem Kopf mit Wochentag", () => {
    expect(neuSeitBesuchSatz(3, besuch)).toEqual({
      fett: "3 neue Funde",
      rest: " seit deinem letzten Besuch am Donnerstag, 08.10.",
    });
    expect(neuSeitBesuchSatz(1, besuch)?.fett).toBe("1 neuer Fund");
    expect(neuSeitBesuchSatz(0, besuch)).toBeNull();
  });
});

describe("Liste ordnen", () => {
  const funde = [
    eintrag("alt", { gefunden_am: "2026-09-21", ereignis_am: "2026-01-01" }),
    eintrag("neu", { gefunden_am: "2026-10-09", kategorie: "abstimmungen", signale: ["abweichler"] }),
    eintrag("mittel", { gefunden_am: "2026-10-01", staerke: "mittel" }),
    eintrag("aus", { gefunden_am: "2026-10-10" }),
  ];
  const nutzer = { aus: { urteil: { wert: "kein_fund" as const } }, mittel: { gemerkt: true } };

  it("sortiert neu Gefundene zuerst und stellt Aussortierte als eigene Gruppe ans Ende", () => {
    const { liste, aussortiert } = listeOrdnen(funde, FILTER0, nutzer);
    expect(liste.map((f) => f.id)).toEqual(["neu", "mittel", "alt"]);
    expect(aussortiert.map((f) => f.id)).toEqual(["aus"]);
  });

  it("filtert nach Kategorie, Stärke, Merkliste und Signal", () => {
    expect(listeOrdnen(funde, { ...FILTER0, kat: "abstimmungen" }, nutzer).liste.map((f) => f.id)).toEqual(["neu"]);
    expect(listeOrdnen(funde, { ...FILTER0, staerke: "mittel" }, nutzer).liste.map((f) => f.id)).toEqual(["mittel"]);
    expect(listeOrdnen(funde, { ...FILTER0, gemerkt: true }, nutzer).liste.map((f) => f.id)).toEqual(["mittel"]);
    expect(listeOrdnen(funde, { ...FILTER0, signal: "abweichler" }, nutzer).liste.map((f) => f.id)).toEqual(["neu"]);
  });

  it("dimmt nur „kein Fund“ und „schon bekannt“, nicht „trifft zu“", () => {
    expect(istAussortiert({ urteil: { wert: "kein_fund" } })).toBe(true);
    expect(istAussortiert({ urteil: { wert: "bekannt" } })).toBe(true);
    expect(istAussortiert({ urteil: { wert: "trifft_zu" } })).toBe(false);
    expect(istAussortiert(undefined)).toBe(false);
  });

  it("zählt je Kachel alle und neue Funde", () => {
    const z = kachelZaehler(
      [eintrag("a", { bestand: false, gefunden_am: "2026-10-09" }), eintrag("b", { kategorie: "personen" })],
      "2026-10-08T10:00:00Z",
    );
    expect(z.alle).toEqual({ anzahl: 2, neu: 1 });
    expect(z.geld).toEqual({ anzahl: 1, neu: 1 });
    expect(z.personen).toEqual({ anzahl: 1, neu: 0 });
    expect(z.vorhaben).toEqual({ anzahl: 0, neu: 0 });
  });

  it("nennt die Trefferzahl, mit Gesamtzahl, sobald ein Filter eingrenzt", () => {
    expect(trefferZahl(56, 56, FILTER0)).toBe("56 Funde");
    expect(trefferZahl(1, 1, FILTER0)).toBe("1 Fund");
    expect(trefferZahl(4, 12, { ...FILTER0, kat: "geld", staerke: "stark" })).toBe("4 von 12");
  });
});

describe("Leer-Texte", () => {
  it("unterscheidet nichts da, Filter leer und Ladefehler", () => {
    expect(leerText({ art: "nichts" }).titel).toBe("Noch keine Funde.");
    const f = leerText({ art: "filter", filter: { ...FILTER0, kat: "personen", gemerkt: true }, ohneGemerkt: 3 });
    expect(f.titel).toBe("Keine gemerkten Funde in Personen, Gremien und Transparenz.");
    expect(f.text).toBe("Ohne „Nur gemerkte“ wären es 3. Merken kannst du jeden Fund mit dem Lesezeichen am Zeilenende.");
    expect(leerText({ art: "filter", filter: { ...FILTER0, staerke: "mittel" }, ohneGemerkt: 0 }).titel).toBe(
      "Keine mittleren Funde in Alle Funde.",
    );
    expect(leerText({ art: "fehler" }).titel).toBe("Die Funde ließen sich gerade nicht laden.");
  });
});

// Eine Test-Abdeckung statt der aus dem Katalog: Welche Gebiete ein Betreiber
// einträgt, ist Sache des Betriebs (storyalarm_katalog.ABDECKUNG).
const ABDECKUNG_TEST = { friesland: ["varel"] };

describe("Leiste „nur in Gebiet X“ je Gebiet", () => {
  it("nennt in einem Gebiet ohne Storyalarm, wo es ihn gibt, und bietet das eigene an", () => {
    const l = abdeckungsLeiste("emsland", ABDECKUNG_TEST);
    expect(l?.titel).toBe("Den Storyalarm gibt es zurzeit nur im Gebiet Friesland/Wilhelmshaven.");
    expect(l?.text).toBe("Sollen wir dir Bescheid geben, wenn es ihn auch für Emsland gibt?");
    expect(l?.knopf).toBe("Benachrichtige mich für Emsland");
    expect(l?.ziel).toBe("Emsland");
    expect(l?.herkunft).toBe("Funde aus dem Gebiet Friesland/Wilhelmshaven");
    expect(l?.vorgemerkt("Emsland", "schmitt@example.org")).toBe(
      "Wir melden uns an schmitt@example.org, wenn der Storyalarm für Emsland startet.",
    );
    // Ohne Bescheid-Wunsch verspricht die Leiste keine Nachricht.
    expect(l?.vorgemerkt("Emsland", null)).toBe("Dein Wunsch für Emsland ist notiert.");
  });

  it("zählt mehrere Gebiete in der Reihenfolge der Gebietsliste auf", () => {
    const l = abdeckungsLeiste("emsland", { aurich: ["norden"], friesland: ["varel"] });
    expect(l?.titel).toBe("Den Storyalarm gibt es zurzeit nur in den Gebieten Friesland/Wilhelmshaven und Landkreis Aurich.");
    expect(l?.herkunft).toBe("Funde aus den Gebieten Friesland/Wilhelmshaven und Landkreis Aurich");
  });

  it("fehlt im abgedeckten Gebiet", () => {
    expect(abdeckungsLeiste("friesland", ABDECKUNG_TEST)).toBeNull();
  });

  it("fehlt, wenn der Storyalarm nirgends läuft; ein Gebiet ohne Slugs zählt nicht", () => {
    expect(abdeckungsLeiste("emsland", {})).toBeNull();
    expect(abdeckungsLeiste("emsland", { friesland: [] })).toBeNull();
    expect(storyalarmEingerichtet({ friesland: [] })).toBe(false);
    expect(storyalarmEingerichtet(ABDECKUNG_TEST)).toBe(true);
    expect(abgedeckteGebiete({ aurich: ["norden"], friesland: ["varel"], emsland: [] })).toEqual(["friesland", "aurich"]);
  });
});

describe("ohne eingetragene Abdeckung", () => {
  it("ist der Storyalarm nirgends eingerichtet, und die Seite sagt das", () => {
    expect(storyalarmEingerichtet({})).toBe(false);
    expect(leerText({ art: "aus" })).toEqual({
      titel: "Für dieses Gebiet ist der Storyalarm nicht eingerichtet.",
      text: "",
    });
  });
});

describe("Links", () => {
  it("öffnet einen Beleg im PDF an der Stelle des Zitats, in neuem Tab", () => {
    // Die Stelle ist das erste zusammenhängende Stück ohne Anführungszeichen:
    // „[…]“ verbindet im Zitat Sätze, die im PDF nicht nebeneinander stehen.
    expect(
      pdfHref({ pdf_url: "https://x/a b.pdf", zitat: "„Eine neue Schätzung liegt seit dem 09.10.2023 vor […] Danach steigen“" }),
    ).toBe(
      "/pdf?src=https%3A%2F%2Fx%2Fa%20b.pdf&nt=1&stelle=Eine%20neue%20Sch%C3%A4tzung%20liegt%20seit%20dem%2009.10.2023%20vor",
    );
    expect(pdfHref({ pdf_url: null, zitat: "x" })).toBeNull();
  });

  it("führt Vorlagen über die Detailseite, Beteiligte nur mit Kennung", () => {
    expect(vorlageHref("melle:15493")).toBe("/vorlage/melle/15493");
    expect(vorlageHref(null)).toBeNull();
    expect(beteiligtenHref({ art: "person", name: "A", person_id: "p-1" })).toBe("/person/p-1");
    expect(beteiligtenHref({ art: "gremium", name: "Rat", gremium_id: "melle:gr_1" })).toBe(
      "/gremium/melle/gr_1",
    );
    expect(beteiligtenHref({ art: "fraktion", name: "SPD" })).toBeNull();
  });
});

const FILTER0 = { kat: "alle", staerke: "alle", gemerkt: false, signal: null } as const;

import { abschnitte, betrag, letzteAkteSatz, pressefragen, verlaufGrafik, verlaufZeilen, type Fund } from "./storyalarm";

function fund(teil: Partial<Fund> = {}): Fund {
  return { ...eintrag("f-3a9c1e0b7d42"), ...teil };
}

describe("Fundseite: Abschnitte", () => {
  it("führt nur Abschnitte mit Daten, in der festen Reihenfolge", () => {
    // Ohne eigene Fragen und ohne Signal aus dem Katalog gibt es keine Pressestelle.
    expect(abschnitte(fund({ befund: "x", signale: ["unbekannt"] })).map((a) => a.id)).toEqual(["befund"]);
    const voll = fund({
      befund: "x",
      verlauf: { art: "kosten", einheit: "EUR", punkte: [{ datum: "2021-01-01", wert: 1 }, { datum: "2022-01-01", wert: 2 }] },
      belege: [{ nr: 1, zitat: "z", quelle: "q" }],
      kontext: [{ art: "absatz", text: "k" }],
      offen: [{ text: "o", frage_pressestelle: "f?" }],
      akten: [{ titel: "a" }],
      beteiligte: [{ art: "person", name: "P" }],
    });
    expect(abschnitte(voll).map((a) => a.label)).toEqual([
      "Befund",
      "Verlauf",
      "Belege",
      "Kontext",
      "Offen und zu prüfen",
      "Pressestelle",
      "Akten",
      "Beteiligte",
    ]);
  });

  it("nimmt die Fragen an die Pressestelle aus „Offen“, sonst die Frage des Hauptsignals", () => {
    expect(pressefragen(fund({ offen: [{ text: "a", frage_pressestelle: "Warum?" }, { text: "b" }] }))).toEqual({
      fragen: ["Warum?"],
      ausKatalog: false,
    });
    expect(pressefragen(fund({ signale: ["kostensprung"], offen: [] }))).toEqual({
      fragen: [
        "Was hat der Rat ursprünglich beschlossen, und wurde er über die Zwischenschritte entschieden oder nur unterrichtet?",
      ],
      ausKatalog: true,
    });
  });

  it("nennt die letzte datierte Akte", () => {
    expect(
      letzteAkteSatz(fund({ akten: [{ datum: "2025-04-30", rolle: "vorlage", titel: "a" }, { datum: "2026-09-29", rolle: "bericht", titel: "b" }, { datum: null, titel: "c" }] })),
    ).toBe("letzte Akte: Bericht vom 29.09.2026");
    expect(letzteAkteSatz(fund({ akten: [], ereignis_am: "2026-06-30" }))).toBe("letzte Akte vom 30.06.2026");
  });
});

describe("Verlauf", () => {
  const verlauf = {
    art: "kosten",
    einheit: "EUR",
    titel: "Gesamtkosten",
    punkte: [
      { datum: "2021-03-16", wert: 4210000, label: "Baubeschluss", status: "beschlossen" },
      { datum: "2022-06-14", wert: 6880000, label: "Nachtrag", status: "beschlossen" },
      { datum: "2026-09-22", wert: 9150000, label: "Kostenschätzung", status: "kenntnis" },
    ],
    referenz: { wert: 4210000, label: "beschlossene Summe" },
  };

  it("schreibt Beträge deutsch, mit geschütztem Leerzeichen vor der Einheit", () => {
    expect(betrag(4210000, "EUR")).toBe("4.210.000 €");
    expect(betrag(64, "prozent")).toBe("64 %");
    expect(betrag(12, "anzahl")).toBe("12");
  });

  it("listet die Stände mit Schritt gegenüber dem vorigen", () => {
    expect(verlaufZeilen(verlauf).map((z) => [z.label, z.wert, z.schritt])).toEqual([
      ["Baubeschluss", "4.210.000 €", "Ausgangswert"],
      ["Nachtrag", "6.880.000 €", "+ 2.670.000 €"],
      ["Kostenschätzung", "9.150.000 €", "+ 2.270.000 €"],
    ]);
  });

  it("zeichnet Kosten als Stufen, mit Bezugslinie und hohlem Punkt für „nur zur Kenntnis“", () => {
    const g = verlaufGrafik(verlauf)!;
    expect(g.stufen).toBe(true);
    expect(g.punkte.map((p) => p.kenntnis)).toEqual([false, false, true]);
    expect(g.punkte.map((p) => p.wertKurz)).toEqual(["4,21", "6,88", "9,15"]);
    expect(g.bezug).not.toBeNull();
    // Die Linie liegt auf dem ersten Punkt, dessen Wert schon dasteht.
    expect(g.bezug?.wertKurz).toBeNull();
    // Höherer Wert liegt weiter oben (kleineres y).
    expect(g.punkte[2].cy).toBeLessThan(g.punkte[0].cy);
    expect(g.pfad.startsWith("M")).toBe(true);
    expect(g.beschreibung).toBe(
      "Gesamtkosten: 4.210.000 € am 16.03.2021, 6.880.000 € am 14.06.2022, 9.150.000 € am 22.09.2026",
    );
  });
});

describe("Verlauf mit Ausgangswert ohne Datum", () => {
  // Ein Ausgangswert ohne Datum, danach zwei datierte Werte.
  const verlauf = {
    art: "kosten",
    einheit: "EUR",
    titel: "Kostenansatz",
    punkte: [
      { datum: "2022-10-04", wert: 31650000, label: "Schätzung", status: "kenntnis" },
      { datum: "2023-06-20", wert: 29900000, label: "Vergabebeschluss", status: "beschlossen" },
    ],
    referenz: { wert: 18300000, label: "Ansatz laut Haushalt 2020", rolle: "ausgang" },
  };

  it("beginnt die Tabelle beim Ausgangswert und rechnet den ersten Schritt von dort", () => {
    expect(verlaufZeilen(verlauf).map((z) => [z.label, z.datum, z.wert, z.schritt])).toEqual([
      ["Ansatz laut Haushalt 2020", "", "18.300.000 €", "Ausgangswert"],
      ["Schätzung", "04.10.2022", "31.650.000 €", "+ 13.350.000 €"],
      ["Vergabebeschluss", "20.06.2023", "29.900.000 €", "− 1.750.000 €"],
    ]);
  });

  it("schreibt den Wert an die gestrichelte Linie, wenn kein Punkt ihn schon trägt", () => {
    expect(verlaufGrafik(verlauf)?.bezug?.wertKurz).toBe("18,30");
  });

  it("führt die Ausgangslinie von der Achse bis zum ersten Punkt und steigt dort an", () => {
    const g = verlaufGrafik(verlauf)!;
    const [erster] = g.punkte;
    expect(g.bezug?.pfad).toBe(`M44,${g.bezug?.y} H${erster.cx} V${erster.cy}`);
    // Eine Vergleichsgröße läuft dagegen über die ganze Breite.
    const vergleich = verlaufGrafik({ ...verlauf, referenz: { ...verlauf.referenz, rolle: "vergleich" } });
    expect(vergleich?.bezug?.pfad).toBe(`M${erster.cx},${vergleich?.bezug?.y} H386`);
  });

  it("lässt eine Vergleichsgröße aus der Tabelle, beschriftet aber ihre Linie", () => {
    const vergleich = { ...verlauf, referenz: { wert: 75000000, label: "Rahmen", rolle: "vergleich" } };
    expect(verlaufZeilen(vergleich)[0].schritt).toBe("Ausgangswert");
    expect(verlaufZeilen(vergleich)[0].label).toBe("Schätzung");
    expect(verlaufGrafik(vergleich)?.bezug?.wertKurz).toBe("75,00");
  });
});

describe("Verlauf ohne Datum", () => {
  // Antrag und Bewilligung ohne Datum: die Fundseite darf daran nicht scheitern.
  const verlauf = {
    art: "kosten",
    einheit: "EUR",
    punkte: [
      { datum: null, wert: 640000, label: "Antrag", status: "beantragt" },
      { datum: null, wert: 320000, label: "Bewilligung", status: "zitiert" },
    ],
  };

  it("zeigt die Tabelle und lässt die Grafik weg", () => {
    expect(verlaufZeilen(verlauf).map((z) => [z.label, z.datum])).toEqual([
      ["Antrag", ""],
      ["Bewilligung", ""],
    ]);
    expect(verlaufGrafik(verlauf)).toBeNull();
  });
});

import { belegNummer, quelleOhneNummer, standSatz, vorlageNummer } from "./storyalarm";

describe("Kleinteile der Anzeige", () => {
  it("nennt den Stand des Nachtlaufs in Berliner Zeit", () => {
    expect(standSatz("2026-10-12T02:12:00Z")).toBe("Nachtlauf 12.10., 4:12 Uhr");
    expect(standSatz(null)).toBe("");
  });

  it("zeigt die Vorlagennummer aus der Kennung und streicht sie vorn aus der Quelle", () => {
    expect(vorlageNummer("musterstadt:DS_2025_0412")).toBe("DS/2025/0412");
    expect(vorlageNummer("melle:2026-123")).toBe("2026-123");
    // Manches RIS führt intern Zahlen; die zeigen wir nicht als Nummer.
    expect(vorlageNummer("melle:15493")).toBe("Vorlage");
    expect(belegNummer({ quelle: "DS/2025/0412, Beschlussvorlage vom 12.03.2025.", vorlage_id: "melle:15493" })).toBe(
      "DS/2025/0412",
    );
    expect(belegNummer({ quelle: "Ebenda.", vorlage_id: "melle:15493" })).toBe("Vorlage");
    expect(quelleOhneNummer("DS/2025/0412, Beschlussvorlage vom 12.03.2025", "DS/2025/0412")).toBe(
      "Beschlussvorlage vom 12.03.2025",
    );
    expect(quelleOhneNummer("Ebenda, mit der Begründung", "DS/2025/0412")).toBe("Ebenda, mit der Begründung");
  });
});

import { verlaufWertSpalte } from "./storyalarm";

describe("verlaufWertSpalte", () => {
  // Der Titel des Verlaufs steht schon in der Überschrift; als Spaltenkopf
  // (nowrap) drückte er die Tabelle über den Seitenrand.
  it("benennt die Wertspalte nach der Einheit, nie nach dem Titel", () => {
    expect(verlaufWertSpalte("EUR")).toBe("Betrag");
    expect(verlaufWertSpalte("anzahl")).toBe("Anzahl");
    expect(verlaufWertSpalte("prozent")).toBe("Anteil");
    expect(verlaufWertSpalte("unbekannt")).toBe("Wert");
  });
});

import { wunschStand } from "./storyalarm";

describe("wunschStand: was die Leiste nach dem Neuladen zeigt", () => {
  const am = "2026-10-12T09:00:00.000Z";
  it("eigenes Gebiet vorgemerkt: der Satz nennt alle vorgemerkten Gebiete, das eigene zuerst, und die Adresse bei Bescheid", () => {
    const s = wunschStand("steinburg", { emsland: { am, bescheid: false }, steinburg: { am, bescheid: true } }, "a@redaktion.example", ABDECKUNG_TEST);
    expect(s.eigenes).toBe(true);
    expect(s.satz).toBe("Wir melden uns an a@redaktion.example, wenn der Storyalarm für Kreis Steinburg und Emsland startet.");
    expect(s.andere).toBeNull();
  });

  it("nur andere Gebiete vorgemerkt: die Leiste bietet das eigene weiter an und nennt die anderen", () => {
    const s = wunschStand("pinneberg", { steinburg: { am, bescheid: true } }, "a@redaktion.example", ABDECKUNG_TEST);
    expect(s.eigenes).toBe(false);
    expect(s.satz).toBeNull();
    expect(s.andere).toBe("Schon vorgemerkt: Kreis Steinburg.");
  });

  it("ohne Wunsch nichts; ein Gebiet heißt im Wunsch wie in der Gebietsliste", () => {
    expect(wunschStand("osnabrueck", undefined, null, ABDECKUNG_TEST)).toEqual({ eigenes: false, satz: null, andere: null, fest: [] });
    // Ohne Adresse gibt es keinen Bescheid; der Wunsch ist damit erledigt.
    expect(wunschStand("osnabrueck", { osnabrueck: { am, bescheid: false } }, null, ABDECKUNG_TEST).satz).toBe(
      "Dein Wunsch für Landkreis Osnabrück ist notiert.",
    );
  });
});

describe("wunschStand: Wunsch ohne Bescheid lässt sich nachträglich mit Bescheid stellen", () => {
  const am = "2026-10-12T09:00:00.000Z";
  it("eigenes Gebiet ohne Bescheid: Knopf bleibt, das Gebiet steht unter „schon vorgemerkt“ und ist nicht fest", () => {
    const s = wunschStand("steinburg", { steinburg: { am, bescheid: false } }, "a@redaktion.example", ABDECKUNG_TEST);
    expect(s.eigenes).toBe(false);
    expect(s.andere).toBe("Schon vorgemerkt: Kreis Steinburg.");
    expect(s.fest).toEqual([]);
  });
  it("fest sind nur Gebiete mit Bescheid", () => {
    const s = wunschStand("pinneberg", { steinburg: { am, bescheid: true }, emsland: { am, bescheid: false } }, "a@redaktion.example", ABDECKUNG_TEST);
    expect(s.fest).toEqual(["steinburg"]);
  });
});
