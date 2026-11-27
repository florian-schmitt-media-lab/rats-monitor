import { describe, it, expect } from "vitest";
import {
  mitgliederAmStichtag,
  besetzungZumStand,
  umbruchStaende,
  type HistorieZeile,
} from "./gremien-stand";
import type { Gremium } from "./gremien";

const z = (
  name: string,
  von: string | null,
  bis: string | null,
  fraktion: string | null = "CDU",
): HistorieZeile => ({ name, fraktion, rolle: "Mitglied", von, bis });

describe("mitgliederAmStichtag", () => {
  it("nimmt, wessen Mitgliedschaft den Stichtag umschliesst", () => {
    const zeilen = [
      z("Vorher ausgeschieden", "2011-11-01", "2021-05-31"),
      z("Damals dabei", "2016-11-01", "2026-10-31"),
      z("Erst spaeter eingezogen", "2026-11-01", null),
    ];
    expect(mitgliederAmStichtag(zeilen, "2021-06-15").map((m) => m.name)).toEqual([
      "Damals dabei",
    ]);
  });

  it("zaehlt den ersten und den letzten Tag mit", () => {
    const zeilen = [z("Erster Tag", "2021-06-15", null), z("Letzter Tag", "2011-01-01", "2021-06-15")];
    expect(mitgliederAmStichtag(zeilen, "2021-06-15").map((m) => m.name)).toEqual([
      "Erster Tag",
      "Letzter Tag",
    ]);
  });

  it("behandelt ein fehlendes `bis` als laufend", () => {
    expect(mitgliederAmStichtag([z("Laeuft", "2021-01-01", null)], "2026-09-16")).toHaveLength(1);
  });

  it("gibt die Zeitraum-Felder nicht mit nach draussen", () => {
    // Was rausgeht, ist ein Mitglied wie in gremien.json — die Ansichten
    // (Popover, Seitenspalte, Gremienseite) rendern denselben Typ.
    const [m] = mitgliederAmStichtag([z("Jemand", "2021-01-01", null)], "2021-06-15");
    expect(m).toEqual({ name: "Jemand", fraktion: "CDU", rolle: "Mitglied" });
  });
});

const g = (extra: Partial<Gremium> = {}): Gremium => ({
  id: "musterstadt:gr_1",
  name: "Rat der Stadt Musterstadt",
  art: "Rat",
  detail_url: null,
  vorsitz: "Heutige Vorsitzende",
  mitglieder: [{ name: "Heute dabei", fraktion: "CDU", rolle: "Mitglied" }],
  fraktionen: { CDU: 1 },
  besetzung_seit: "2021-11",
  ...extra,
});

const HEUTE = "2026-09-16";

// Historie eines Gremiums; `ab` sagt, ab wann die Liste vollstaendig ist.
const h = (zeilen: HistorieZeile[], ab = "1996-01-01") => ({ ab, zeilen });

describe("besetzungZumStand", () => {
  it("zeigt ohne Stichtag den heutigen Stand und sagt nichts dazu", () => {
    const b = besetzungZumStand(g(), null, null, HEUTE);
    expect(b.stand).toBe("heute");
    expect(b.titel).toBe("Mitglieder (heutiger Stand)");
    expect(b.hinweis).toBeNull();
    expect(b.gremium.mitglieder.map((m) => m.name)).toEqual(["Heute dabei"]);
  });

  it("behandelt einen Stichtag von heute oder spaeter als heutigen Stand", () => {
    // Fuer die Zukunft gibt es keine andere Besetzung als die heutige, und
    // behaupten laesst sich darueber nichts.
    expect(besetzungZumStand(g(), HEUTE, null, HEUTE).stand).toBe("heute");
    expect(besetzungZumStand(g(), "2027-01-01", null, HEUTE).hinweis).toBeNull();
  });

  it("tauscht die Liste gegen die Besetzung zum Stichtag", () => {
    const zeilen = [
      z("Damals dabei", "2016-11-01", "2021-10-31", "SPD"),
      z("Heute dabei", "2021-11-01", null, "CDU"),
    ];
    const b = besetzungZumStand(g(), "2021-06-15", h(zeilen), HEUTE);
    expect(b.stand).toBe("historisch");
    expect(b.stichtag).toBe("2021-06-15");
    expect(b.titel).toBe("Mitglieder am 15.06.2021");
    expect(b.gremium.mitglieder.map((m) => m.name)).toEqual(["Damals dabei"]);
    // Keine Fraktions-BALKEN fuer einen alten Stand: personen.fraktion ist der
    // heutige Stand einer Person, kein Verlauf. Im Musterstaedter Rat vom
    // 15.06.2021 fehlt sie bei 19 von 52 Mitgliedern — ein Diagramm daraus
    // waere eine falsche Zahlenbehauptung.
    expect(b.gremium.fraktionen).toEqual({});
    // Der heutige Vorsitz ist keine Aussage ueber damals.
    expect(b.gremium.vorsitz).toBeNull();
    // Statt des Warnsatzes steht hier der Vorbehalt zur Fraktion.
    expect(b.hinweis).toMatch(/zuletzt bekannte Stand/);
  });

  it("faellt ohne Historie auf den heutigen Stand samt Warnsatz zurueck", () => {
    const b = besetzungZumStand(g(), "2021-06-15", null, HEUTE);
    expect(b.stand).toBe("heute");
    expect(b.gremium.mitglieder.map((m) => m.name)).toEqual(["Heute dabei"]);
    expect(b.hinweis).toMatch(/anders besetzt/);
  });

  it("verwirft eine Historie, in der auch nur eine Zeile kein `von` traegt", () => {
    // Lieber schweigen als raten: eine undatierte Zeile faellt beim Filtern
    // stillschweigend raus und machte die Liste damit zu kurz.
    const zeilen = [z("Datiert", "2016-11-01", null), z("Undatiert", null, null)];
    const b = besetzungZumStand(g(), "2021-06-15", h(zeilen), HEUTE);
    expect(b.stand).toBe("heute");
    expect(b.hinweis).toMatch(/anders besetzt/);
  });

  it("zeigt keine leere Liste, wenn zum Stichtag niemand passt", () => {
    // Eine leere Liste laese sich wie „aufgeloest"; der Warnsatz ist die
    // ehrlichere Auskunft.
    const zeilen = [z("Erst spaeter", "2021-11-01", null)];
    const b = besetzungZumStand(g(), "2021-06-15", h(zeilen), HEUTE);
    expect(b.stand).toBe("heute");
    expect(b.gremium.mitglieder).toHaveLength(1);
  });

  it("bietet bei einem aufgeloesten Gremium keinen Sprung in die Historie an", () => {
    const b = besetzungZumStand(g({ aufgeloest: true, mitglieder: [] }), null, null, HEUTE);
    expect(b.historieMoeglich).toBe(false);
  });

  it("schweigt zur Fraktion, wenn die alte Liste ohnehin keine nennt", () => {
    const zeilen = [z("Damals dabei", "2016-11-01", "2021-10-31", null)];
    const b = besetzungZumStand(g(), "2021-06-15", h(zeilen), HEUTE);
    expect(b.stand).toBe("historisch");
    expect(b.hinweis).toBeNull();
  });

  it("schweigt, wenn der Stichtag vor dem Beginn der Kenntnis liegt", () => {
    // Der gemischt datierte Fall (Landkreis Osnabrueck: 856 von 1.393 Zeilen
    // datiert). Die datierte Teilmenge allein waere eine zu kurze Liste, die
    // richtig aussieht — deshalb entscheidet `ab`, nicht die einzelne Zeile.
    const zeilen = [z("Lange dabei", "2016-11-01", null)];
    const b = besetzungZumStand(g(), "2021-06-15", h(zeilen, "2026-09-16"), HEUTE);
    expect(b.stand).toBe("heute");
    expect(b.hinweis).toMatch(/anders besetzt/);
  });

  it("verraet ohne geladene Historie am Index, ob ein frueherer Stand zu holen ist", () => {
    // Das Popover laedt das Historien-Artefakt nicht (es steckt in bis zu 400
    // Karten). `besetzung_seit` steht genau an den datierten Gremien und ist
    // damit der Indikator, ob sich der Sprung lohnt.
    expect(besetzungZumStand(g(), "2021-06-15", null, HEUTE).historieMoeglich).toBe(true);
    expect(
      besetzungZumStand(g({ besetzung_seit: undefined }), "2021-06-15", null, HEUTE)
        .historieMoeglich,
    ).toBe(false);
  });
});

describe("umbruchStaende", () => {
  // Gemessen am Musterstaedter Rat: an den Wahlperiodengrenzen enden 20 bis 31
  // Mitgliedschaften am selben Tag (31.10.2006/2011/2016/2021), und direkt
  // danach ziehen 23 bis 24 Menschen ein.
  const periode = (ende: string, nachfolgerAb: string, n: number): HistorieZeile[] => [
    ...Array.from({ length: n }, (_, i) => z(`Alt ${ende} ${i}`, "2000-01-01", ende)),
    ...Array.from({ length: n }, (_, i) => z(`Neu ${ende} ${i}`, nachfolgerAb, null)),
  ];

  it("bietet die Tage an, an denen ein ganzer Schwung ausschied und ein neuer nachrueckte", () => {
    const zeilen = [
      ...periode("2016-10-31", "2016-11-01", 4),
      ...periode("2021-10-31", "2021-11-01", 4),
    ];
    expect(umbruchStaende(zeilen, HEUTE)).toEqual([
      { stand: "2021-10-31", ausgeschieden: 4 },
      { stand: "2016-10-31", ausgeschieden: 4 },
    ]);
  });

  it("uebergeht einen Tag, an dem niemand nachrueckte", () => {
    // Genau so sieht ein Abbruch der Datenerhebung aus: alle Mitgliedschaften
    // enden am selben Tag, und danach kommt nichts. Das ist kein Umbruch,
    // sondern eine Luecke — und ein Stand von da waere eine Falschaussage.
    const zeilen = Array.from({ length: 8 }, (_, i) => z(`Wer ${i}`, "2021-11-01", "2026-07-09"));
    expect(umbruchStaende(zeilen, HEUTE)).toEqual([]);
  });

  it("uebergeht einzelne Wechsel", () => {
    const zeilen = [
      z("Nachruecker fuer A", "2019-05-01", null),
      z("A", "2016-11-01", "2019-04-30"),
      ...periode("2021-10-31", "2021-11-01", 4),
    ];
    expect(umbruchStaende(zeilen, HEUTE).map((s) => s.stand)).toEqual(["2021-10-31"]);
  });

  it("bietet nichts aus der Zukunft an", () => {
    const zeilen = periode("2027-10-31", "2027-11-01", 5);
    expect(umbruchStaende(zeilen, HEUTE)).toEqual([]);
  });
});
