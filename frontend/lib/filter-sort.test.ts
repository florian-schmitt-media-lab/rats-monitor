import { describe, it, expect } from "vitest";
import {
  type FilterOption,
  groupByCity,
  keepGremiumFilter,
  stadtFacet,
  memberFacet,
  membersOf,
  isSamtgemeinde,
  samtgemeindeOf,
  memberDisplay,
  samtgemeindeShort,
  countKommunen,
  recordHasOcrDoc,
  recordMatchesText,
  facetCounts,
  searchTier,
  stadtFacetForName,
  memberFacetForName,
  baueAufschluesselung,
  FESTE_AUFSCHLUESSELUNG,
  unterChipUeberschrift,
  memberDisplayIn,
  mitgliederSatz,
} from "./filter-sort";

const opt = (
  value: string,
  name: string,
  stadt: string,
  count = 1
): FilterOption => ({ value, name, stadt, count });

describe("groupByCity", () => {
  it("gruppiert nach Stadt, Städte alphabetisch, Einträge je Stadt alphabetisch", () => {
    const input = [
      opt("d1", "Umwelt", "Musterstadt"),
      opt("d2", "Bauamt", "Melle"),
      opt("d3", "Städtebau", "Musterstadt"),
      opt("d4", "Bauamt", "Musterstadt"),
    ];
    const groups = groupByCity(input);
    expect(groups.map((g) => g.stadt)).toEqual(["Melle", "Musterstadt"]);
    expect(groups[0].options.map((o) => o.name)).toEqual(["Bauamt"]);
    expect(groups[1].options.map((o) => o.name)).toEqual([
      "Bauamt",
      "Städtebau",
      "Umwelt",
    ]);
  });

  it("sortiert Städte mit Umlauten nach deutscher Locale (ä ~ a)", () => {
    const input = [
      opt("a", "X", "Zwickau"),
      opt("b", "Y", "Ändern"),
      opt("c", "Z", "Aachen"),
    ];
    expect(groupByCity(input).map((g) => g.stadt)).toEqual([
      "Aachen",
      "Ändern",
      "Zwickau",
    ]);
  });

  it("liefert für leere Eingabe eine leere Liste", () => {
    expect(groupByCity([])).toEqual([]);
  });

  it("verändert das Eingabe-Array nicht", () => {
    const input = [opt("d2", "B", "M"), opt("d1", "A", "M")];
    const before = input.map((o) => o.value);
    groupByCity(input);
    expect(input.map((o) => o.value)).toEqual(before);
  });
});

describe("stadtFacet (Top-Stadt-Facette)", () => {
  it("gibt für gewöhnliche Kommunen schlicht die Portal-Stadt zurück", () => {
    expect(stadtFacet({ slug: "melle", stadt: "Melle" })).toBe("Melle");
    expect(stadtFacet({ slug: "musterstadt", stadt: "Musterstadt" })).toBe(
      "Musterstadt"
    );
  });

  it("kollabiert ALLE Bersenbrück-Records auf die eine Samtgemeinde-Facette", () => {
    const b = (kommune: string) =>
      stadtFacet({ slug: "bersenbrueck", stadt: "Bersenbrück", kommune });
    // Auch die Stadt Bersenbrück selbst gehört jetzt unter die Samtgemeinde-Pille
    // (sie ist eine der Mitgliedsgemeinden, nicht mehr eine eigene Top-Pille).
    expect(b("Stadt Bersenbrück")).toBe("Samtgemeinde Bersenbrück");
    expect(b("Samtgemeinde Bersenbrück")).toBe("Samtgemeinde Bersenbrück");
    expect(b("Gemeinde Rieste")).toBe("Samtgemeinde Bersenbrück");
    expect(b("Gemeinde Alfhausen")).toBe("Samtgemeinde Bersenbrück");
    expect(b("Gemeinde Eggermühlen")).toBe("Samtgemeinde Bersenbrück");
  });

  it("kollabiert alle Fürstenau-Records auf die eine Samtgemeinde Fürstenau", () => {
    const f = (kommune: string) =>
      stadtFacet({ slug: "fuerstenau", stadt: "Fürstenau", kommune });
    expect(f("Samtgemeinde Fürstenau")).toBe("Samtgemeinde Fürstenau");
    expect(f("Stadt Fürstenau")).toBe("Samtgemeinde Fürstenau");
    expect(f("Gemeinde Berge")).toBe("Samtgemeinde Fürstenau");
    expect(f("Gemeinde Bippen")).toBe("Samtgemeinde Fürstenau");
  });

  it("kollabiert alle Neuenkirchen-Records auf die eine Samtgemeinde Neuenkirchen", () => {
    const f = (kommune: string) =>
      stadtFacet({ slug: "neuenkirchen", stadt: "Neuenkirchen", kommune });
    expect(f("Samtgemeinde Neuenkirchen")).toBe("Samtgemeinde Neuenkirchen");
    expect(f("Gemeinde Merzen")).toBe("Samtgemeinde Neuenkirchen");
    expect(f("Gemeinde Neuenkirchen")).toBe("Samtgemeinde Neuenkirchen");
    expect(f("Gemeinde Voltlage")).toBe("Samtgemeinde Neuenkirchen");
  });

  it("ordnet den eigenständigen slug neuenkirchentalfeld KEINER Samtgemeinde zu", () => {
    // Verwechslungsschutz: Neuenkirchen-Talfeld ist eine eigene Stadt, keine SG.
    // Der Matcher darf nur exakt auf slug === "neuenkirchen" greifen, nicht auf Präfixe.
    expect(
      stadtFacet({ slug: "neuenkirchentalfeld", stadt: "Neuenkirchen-Talfeld" })
    ).toBe("Neuenkirchen-Talfeld");
  });

  it("nutzt bei Bersenbrück die dienststelle, solange der Index keine kommune trägt", () => {
    expect(
      stadtFacet({ slug: "bersenbrueck", dienststelle: "Stadt Bersenbrück" })
    ).toBe("Samtgemeinde Bersenbrück");
  });

  it("ordnet Bersenbrück ohne jede Kommune-Angabe der Samtgemeinde zu (Sammelfall)", () => {
    expect(stadtFacet({ slug: "bersenbrueck", stadt: "Bersenbrück" })).toBe(
      "Samtgemeinde Bersenbrück"
    );
  });

  it("liefert für eine fehlende Portal-Stadt einen leeren String", () => {
    expect(stadtFacet({ slug: "melle", stadt: null })).toBe("");
  });
});

describe("memberFacet (Einzelgemeinde einer Samtgemeinde)", () => {
  it("liest bei Bersenbrück die Mitgliedsgemeinde aus kommune (Vorrang) bzw. dienststelle", () => {
    expect(memberFacet({ slug: "bersenbrueck", kommune: "Gemeinde Rieste" })).toBe(
      "Gemeinde Rieste"
    );
    expect(memberFacet({ slug: "bersenbrueck", kommune: "Stadt Bersenbrück" })).toBe(
      "Stadt Bersenbrück"
    );
    expect(
      memberFacet({
        slug: "bersenbrueck",
        kommune: "Gemeinde Gehrde",
        dienststelle: "Bauamt",
      })
    ).toBe("Gemeinde Gehrde");
    expect(
      memberFacet({ slug: "bersenbrueck", dienststelle: "Gemeinde Alfhausen" })
    ).toBe("Gemeinde Alfhausen");
    // ganz ohne Angabe: SG-Ebene selbst
    expect(memberFacet({ slug: "bersenbrueck" })).toBe("Samtgemeinde Bersenbrück");
  });

  it("liest bei Fürstenau die Mitgliedsgemeinde aus kommune (Vorrang) bzw. dienststelle", () => {
    expect(memberFacet({ slug: "fuerstenau", kommune: "Gemeinde Berge" })).toBe(
      "Gemeinde Berge"
    );
    expect(memberFacet({ slug: "fuerstenau", kommune: "Stadt Fürstenau" })).toBe(
      "Stadt Fürstenau"
    );
    expect(
      memberFacet({
        slug: "fuerstenau",
        kommune: "Gemeinde Bippen",
        dienststelle: "Bauamt",
      })
    ).toBe("Gemeinde Bippen");
    expect(
      memberFacet({ slug: "fuerstenau", dienststelle: "Gemeinde Berge" })
    ).toBe("Gemeinde Berge");
    // ganz ohne Angabe: SG-Ebene selbst
    expect(memberFacet({ slug: "fuerstenau" })).toBe("Samtgemeinde Fürstenau");
  });

  it("liest bei Neuenkirchen die Mitgliedsgemeinde aus kommune (Vorrang) bzw. dienststelle", () => {
    expect(memberFacet({ slug: "neuenkirchen", kommune: "Gemeinde Merzen" })).toBe(
      "Gemeinde Merzen"
    );
    expect(
      memberFacet({ slug: "neuenkirchen", kommune: "Gemeinde Voltlage" })
    ).toBe("Gemeinde Voltlage");
    expect(
      memberFacet({ slug: "neuenkirchen", dienststelle: "Gemeinde Neuenkirchen" })
    ).toBe("Gemeinde Neuenkirchen");
    // ganz ohne Angabe: SG-Ebene selbst
    expect(memberFacet({ slug: "neuenkirchen" })).toBe("Samtgemeinde Neuenkirchen");
  });

  it("liefert null für Kommunen ohne Samtgemeinde-Aufschlüsselung", () => {
    expect(memberFacet({ slug: "melle", stadt: "Melle" })).toBeNull();
    expect(memberFacet({ slug: "musterstadt", stadt: "Musterstadt" })).toBeNull();
    // Verwechslungsschutz: eigenständiger slug, KEINE SG-Zuordnung.
    expect(
      memberFacet({ slug: "neuenkirchentalfeld", stadt: "Neuenkirchen-Talfeld" })
    ).toBeNull();
  });
});

describe("membersOf / isSamtgemeinde", () => {
  it("listet alle sieben Bersenbrück-Mitglieder in Anzeige-Reihenfolge (SG-Ebene zuerst)", () => {
    // Ankum und Kettenkamp sind Mandanten desselben Portals (ris.bersenbrueck.de,
    // gr0040 __cpanr=4 und 7); ohne sie stünden sie auf der Karte als „nicht erfasst".
    expect(membersOf("Samtgemeinde Bersenbrück")).toEqual([
      "Samtgemeinde Bersenbrück",
      "Stadt Bersenbrück",
      "Gemeinde Alfhausen",
      "Gemeinde Ankum",
      "Gemeinde Eggermühlen",
      "Gemeinde Gehrde",
      "Gemeinde Kettenkamp",
      "Gemeinde Rieste",
    ]);
  });

  it("ordnet eine Ankumer Sitzung der Samtgemeinde Bersenbrück zu", () => {
    expect(samtgemeindeOf("Gemeinde Ankum")).toBe("Samtgemeinde Bersenbrück");
    expect(samtgemeindeOf("Gemeinde Kettenkamp")).toBe("Samtgemeinde Bersenbrück");
  });

  it("listet die Fürstenau-Mitglieder (SG-Ebene, dann Stadt, dann Gemeinden alphabetisch)", () => {
    expect(membersOf("Samtgemeinde Fürstenau")).toEqual([
      "Samtgemeinde Fürstenau",
      "Stadt Fürstenau",
      "Gemeinde Berge",
      "Gemeinde Bippen",
    ]);
  });

  it("listet die Neuenkirchen-Mitglieder (SG-Ebene zuerst, dann Gemeinden alphabetisch)", () => {
    expect(membersOf("Samtgemeinde Neuenkirchen")).toEqual([
      "Samtgemeinde Neuenkirchen",
      "Gemeinde Merzen",
      "Gemeinde Neuenkirchen",
      "Gemeinde Voltlage",
    ]);
  });

  it("liefert für eine gewöhnliche Stadt eine leere Member-Liste", () => {
    expect(membersOf("Melle")).toEqual([]);
    // eigenständiger slug ohne SG-Aufschlüsselung
    expect(membersOf("Neuenkirchen-Talfeld")).toEqual([]);
  });

  it("isSamtgemeinde erkennt nur die drei Samtgemeinde-Top-Facetten", () => {
    expect(isSamtgemeinde("Samtgemeinde Bersenbrück")).toBe(true);
    expect(isSamtgemeinde("Samtgemeinde Fürstenau")).toBe(true);
    expect(isSamtgemeinde("Samtgemeinde Neuenkirchen")).toBe(true);
    expect(isSamtgemeinde("Melle")).toBe(false);
    expect(isSamtgemeinde("Neuenkirchen-Talfeld")).toBe(false);
    expect(isSamtgemeinde("")).toBe(false);
  });
});

describe("samtgemeindeOf", () => {
  it("findet die Samtgemeinde-Top-Facette zu einem Member", () => {
    expect(samtgemeindeOf("Gemeinde Rieste")).toBe("Samtgemeinde Bersenbrück");
    expect(samtgemeindeOf("Stadt Bersenbrück")).toBe("Samtgemeinde Bersenbrück");
    // die SG-Ebene selbst gehört zu ihrer Samtgemeinde
    expect(samtgemeindeOf("Samtgemeinde Fürstenau")).toBe("Samtgemeinde Fürstenau");
  });

  it("findet die Samtgemeinde zu Fürstenau- und Neuenkirchen-Mitgliedern", () => {
    expect(samtgemeindeOf("Stadt Fürstenau")).toBe("Samtgemeinde Fürstenau");
    expect(samtgemeindeOf("Gemeinde Bippen")).toBe("Samtgemeinde Fürstenau");
    expect(samtgemeindeOf("Gemeinde Merzen")).toBe("Samtgemeinde Neuenkirchen");
    // die als Gemeinde geführte Neuenkirchen gehört zur SG Neuenkirchen
    expect(samtgemeindeOf("Gemeinde Neuenkirchen")).toBe(
      "Samtgemeinde Neuenkirchen"
    );
  });

  it("liefert null für einen Nicht-Member", () => {
    expect(samtgemeindeOf("Melle")).toBeNull();
    expect(samtgemeindeOf("Neuenkirchen-Talfeld")).toBeNull();
  });
});

describe("memberDisplay", () => {
  it("weist die SG-Ebene als Verwaltung aus (löst die Dopplung mit der Top-Pille)", () => {
    expect(memberDisplay("Samtgemeinde Bersenbrück")).toBe(
      "Samtgemeinde (Verwaltung)"
    );
    expect(memberDisplay("Samtgemeinde Fürstenau")).toBe("Samtgemeinde (Verwaltung)");
  });

  it("gibt gewöhnliche Mitgliedsgemeinden unverändert zurück", () => {
    expect(memberDisplay("Gemeinde Rieste")).toBe("Gemeinde Rieste");
    expect(memberDisplay("Gemeinde Berge")).toBe("Gemeinde Berge");
    expect(memberDisplay("Stadt Bersenbrück")).toBe("Stadt Bersenbrück");
  });
});

describe("memberDisplayIn", () => {
  it("weist die Amtsebene als Verwaltung aus", () => {
    expect(memberDisplayIn("Amt Landschaft Sylt", "Amt Landschaft Sylt")).toBe("Amt (Verwaltung)");
    expect(memberDisplayIn("Amt Landschaft Sylt", "Gemeinde Kampen")).toBe("Gemeinde Kampen");
  });
  it("verhält sich bei den Samtgemeinden wie memberDisplay", () => {
    expect(memberDisplayIn("Samtgemeinde Fürstenau", "Samtgemeinde Fürstenau")).toBe(
      "Samtgemeinde (Verwaltung)"
    );
    expect(memberDisplayIn("Samtgemeinde Fürstenau", "Gemeinde Berge")).toBe("Gemeinde Berge");
  });
});

describe("mitgliederSatz", () => {
  it("zählt JEDE der drei Samtgemeinden vollständig auf (unverändert zu vorher)", () => {
    for (const sg of [
      "Samtgemeinde Bersenbrück",
      "Samtgemeinde Fürstenau",
      "Samtgemeinde Neuenkirchen",
    ]) {
      const mitglieder = membersOf(sg);
      expect(mitgliederSatz(sg, mitglieder)).toBe(
        mitglieder.filter((m) => m !== sg).join(", ")
      );
    }
  });

  it("kürzt lange Amtslisten und nennt die Zahl der übrigen", () => {
    const top = "Amt Beispielweide";
    const mitglieder = [
      top,
      "Stadt Kleeau",
      "Gemeinde Mohnau",
      "Gemeinde Erlenau",
      "Gemeinde Birkenau",
      "Gemeinde Ulmenhain",
      "Gemeinde Eschenhain",
      "Gemeinde Weidenau",
      "Gemeinde Kiefernau-Weidenhain",
      "Gemeinde Buchenhain",
      "Gemeinde Rosenau",
    ];
    expect(mitgliederSatz(top, mitglieder)).toBe(
      "Stadt Kleeau, Gemeinde Mohnau, Gemeinde Erlenau, Gemeinde Birkenau, " +
        "Gemeinde Ulmenhain, Gemeinde Eschenhain, Gemeinde Weidenau und 3 weitere"
    );
  });

  it("sagt bei genau einem Rest \u201eeine weitere\u201c, nicht \u201e1 weitere\u201c", () => {
    const m = ["a", "b", "c", "d", "e", "f", "g", "h"];
    expect(mitgliederSatz("Amt X", m)).toBe("a, b, c, d, e, f, g und eine weitere");
  });

  it("liefert für eine Kommune ohne Mitglieder den leeren Satz", () => {
    expect(mitgliederSatz("Melle", [])).toBe("");
  });
});

describe("samtgemeindeShort", () => {
  it("entfernt das Samtgemeinde-Präfix für die Unter-Chip-Überschrift", () => {
    expect(samtgemeindeShort("Samtgemeinde Bersenbrück")).toBe("Bersenbrück");
    expect(samtgemeindeShort("Samtgemeinde Fürstenau")).toBe("Fürstenau");
  });
  it("lässt Namen ohne Präfix unverändert", () => {
    expect(samtgemeindeShort("Melle")).toBe("Melle");
  });

  it("kürzt ein AMT nicht — der Kurzname wäre falsch", () => {
    // "Amt Probeacker" -> "Probeacker" behauptete die Gemeinde Probeacker, die eines
    // seiner fünf Mitglieder IST; ein Amt, das nach einer Landschaft heißt,
    // ergäbe gekürzt gar keinen Ortsnamen. Gekürzt wird deshalb nur das Wort "Samtgemeinde".
    expect(samtgemeindeShort("Amt Beispielweide")).toBe("Amt Beispielweide");
    expect(samtgemeindeShort("Amt Probeacker")).toBe("Amt Probeacker");
  });
});

describe("unterChipUeberschrift", () => {
  it("nennt die Samtgemeinde kurz und das Amt vollständig", () => {
    expect(unterChipUeberschrift("Samtgemeinde Bersenbrück")).toBe(
      "Gemeinden in Bersenbrück"
    );
    expect(unterChipUeberschrift("Amt Beispielweide")).toBe(
      "Gemeinden im Amt Beispielweide"
    );
  });

  it("nennt eine Verwaltungsgemeinschaft mit Genitiv und Kommunen statt Gemeinden", () => {
    // Im Verbund stehen auch Städte (Probekamp, Probeholm) und ein ganzes Amt.
    expect(unterChipUeberschrift("Verwaltungsgemeinschaft Probekamp")).toBe(
      "Kommunen der Verwaltungsgemeinschaft Probekamp"
    );
  });
});

describe("Ämter: Facetten aus den Daten", () => {
  it.each([
    ["itzehoeland", "Amt Itzehoe-Land", "Gemeinde Lohbarbek"],
    ["amtsylt", "Amt Landschaft Sylt", "Gemeinde Kampen"],
  ])("%s schlüsselt seine Kommunen aus den Daten auf", (slug, stadt, kommune) => {
    const v = { slug, stadt, kommune };
    expect(stadtFacet(v)).toBe(stadt);
    expect(memberFacet(v)).toBe(kommune);
  });

  it("amtsfreie Gemeinden und Städte bleiben ohne Aufschlüsselung", () => {
    for (const [slug, stadt] of [
      ["gemeindesylt", "Gemeinde Sylt"],
      ["uetersen", "Stadt Uetersen"],
      ["papenburg", "Stadt Papenburg"],
    ]) {
      expect(memberFacet({ slug, stadt, kommune: stadt })).toBeNull();
    }
  });

  it("führt eine Amts-Vorlage unter dem Amt und weist sie ihrer Gemeinde zu", () => {
    const v = {
      slug: "itzehoeland",
      stadt: "Amt Itzehoe-Land",
      kommune: "Gemeinde Hohenaspe",
      dienststelle: "Gemeinde Hohenaspe",
    };
    expect(stadtFacet(v)).toBe("Amt Itzehoe-Land");
    expect(memberFacet(v)).toBe("Gemeinde Hohenaspe");
  });

  it("rechnet einen Record ohne kommune der Amtsebene zu (kein erfundener Wert)", () => {
    // Die Dienststelle trägt bei Ämtern das Gremium, nicht die Kommune, und
    // wird deshalb nicht befragt.
    const v = {
      slug: "amtsylt",
      stadt: "Amt Landschaft Sylt",
      kommune: null,
      dienststelle: "Amtsausschuss",
    };
    expect(stadtFacet(v)).toBe("Amt Landschaft Sylt");
    expect(memberFacet(v)).toBe("Amt Landschaft Sylt");
  });
});

describe("baueAufschluesselung", () => {
  const amtsRecords = [
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Wenningstedt-Braderup" },
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde List auf Sylt" },
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: null },
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Hörnum" },
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Kampen" },
    // zweite Vorlage derselben Gemeinde: darf keinen zweiten Chip erzeugen
    { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Hörnum" },
  ];

  it("schlüsselt ein Amt aus den Daten auf, Amtsebene zuerst, Rest alphabetisch", () => {
    expect(baueAufschluesselung(amtsRecords).membersOf("Amt Landschaft Sylt")).toEqual([
      "Amt Landschaft Sylt",
      "Gemeinde Hörnum",
      "Gemeinde Kampen",
      "Gemeinde List auf Sylt",
      "Gemeinde Wenningstedt-Braderup",
    ]);
  });

  it("lässt die Amtsebene weg, wenn keine Vorlage auf ihr liegt", () => {
    // Ein Chip "Amt (Verwaltung)" mit 0 Treffern wäre eine leere Behauptung
    // über die Quelle.
    const recs = [
      { slug: "itzehoeland", stadt: "Amt Itzehoe-Land", kommune: "Gemeinde Hohenaspe" },
      { slug: "itzehoeland", stadt: "Amt Itzehoe-Land", kommune: "Gemeinde Kleve" },
    ];
    expect(baueAufschluesselung(recs).membersOf("Amt Itzehoe-Land")).toEqual([
      "Gemeinde Hohenaspe",
      "Gemeinde Kleve",
    ]);
  });

  it("behandelt ein Amt ohne Records wie eine gewöhnliche Stadt", () => {
    // Ein Amt mit null Gemeinden (etwa mitten im Backfill) wäre unauswählbar,
    // es muss eine schlichte Pille sein.
    const a = baueAufschluesselung([{ slug: "melle", stadt: "Melle" }]);
    expect(a.isSamtgemeinde("Amt Itzehoe-Land")).toBe(false);
    expect(a.membersOf("Amt Itzehoe-Land")).toEqual([]);
    expect(a.samtgemeindeOf("Amt Itzehoe-Land")).toBeNull();
  });

  it("schlüsselt ein Amt mit nur EINER Kommune noch nicht auf", () => {
    const recs = [
      { slug: "itzehoeland", stadt: "Amt Itzehoe-Land", kommune: "Gemeinde Kleve" },
      { slug: "itzehoeland", stadt: "Amt Itzehoe-Land", kommune: "Gemeinde Kleve" },
    ];
    const a = baueAufschluesselung(recs);
    expect(a.isSamtgemeinde("Amt Itzehoe-Land")).toBe(false);
    expect(a.membersOf("Amt Itzehoe-Land")).toEqual([]);
    // und der Einzel-Member meldet auch kein Amt zurück
    expect(a.samtgemeindeOf("Gemeinde Kleve")).toBeNull();
  });

  it("erkennt das Amt als aufgeschlüsselt und findet das Amt zu einer Gemeinde", () => {
    const a = baueAufschluesselung(amtsRecords);
    expect(a.isSamtgemeinde("Amt Landschaft Sylt")).toBe(true);
    expect(a.samtgemeindeOf("Gemeinde Kampen")).toBe("Amt Landschaft Sylt");
    // die Amtsebene selbst gehört zu ihrem Amt (wie die SG-Ebene zur SG)
    expect(a.samtgemeindeOf("Amt Landschaft Sylt")).toBe("Amt Landschaft Sylt");
  });

  it("lässt die drei Samtgemeinden unangetastet, auch neben Ämtern", () => {
    const a = baueAufschluesselung([
      ...amtsRecords,
      // nur EINE Bersenbrück-Vorlage im Datensatz: die feste Liste gilt trotzdem
      { slug: "bersenbrueck", stadt: "Bersenbrück", kommune: "Gemeinde Rieste" },
    ]);
    expect(a.membersOf("Samtgemeinde Bersenbrück")).toEqual(
      membersOf("Samtgemeinde Bersenbrück")
    );
    expect(a.membersOf("Samtgemeinde Fürstenau")).toEqual(
      membersOf("Samtgemeinde Fürstenau")
    );
    expect(a.isSamtgemeinde("Samtgemeinde Fürstenau")).toBe(true);
    expect(a.samtgemeindeOf("Gemeinde Merzen")).toBe("Samtgemeinde Neuenkirchen");
  });

  it("FESTE_AUFSCHLUESSELUNG verhält sich wie die Modul-Funktionen", () => {
    expect(FESTE_AUFSCHLUESSELUNG.membersOf("Samtgemeinde Fürstenau")).toEqual(
      membersOf("Samtgemeinde Fürstenau")
    );
    expect(FESTE_AUFSCHLUESSELUNG.isSamtgemeinde("Amt Itzehoe-Land")).toBe(false);
  });
});

describe("countKommunen", () => {
  it("zählt Samtgemeinde-Mitglieder EINZELN, nicht als eine kollabierte Pille", () => {
    const recs = [
      { slug: "melle", stadt: "Melle" },
      { slug: "melle", stadt: "Melle" }, // Duplikat zählt nur einmal
      { slug: "belm", stadt: "Belm" },
      // Bersenbrück: SG-Ebene + zwei verschiedene Mitgliedsgemeinden = 3
      { slug: "bersenbrueck", kommune: "Samtgemeinde Bersenbrück" },
      { slug: "bersenbrueck", kommune: "Stadt Bersenbrück" },
      { slug: "bersenbrueck", kommune: "Gemeinde Rieste" },
      // Fürstenau: zwei verschiedene Mitgliedsgemeinden = 2
      { slug: "fuerstenau", stadt: "Fürstenau", kommune: "Gemeinde Berge" },
      { slug: "fuerstenau", stadt: "Fürstenau", kommune: "Gemeinde Bippen" },
    ];
    // Melle + Belm + 3×Bersenbrück-Ebenen + 2×Fürstenau = 7
    expect(countKommunen(recs)).toBe(7);
  });

  it("liefert 0 für einen leeren Bestand", () => {
    expect(countKommunen([])).toBe(0);
  });

  it("ignoriert Records ohne jede Ortsangabe", () => {
    expect(countKommunen([{ slug: "melle", stadt: null }, {}])).toBe(0);
  });

  it("zählt die Gemeinden eines Amts EINZELN, nicht als eine Amts-Pille", () => {
    const recs = [
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Kampen" },
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Hörnum" },
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Gemeinde Hörnum" },
      // Amtsebene selbst: eigene Kommune
      { slug: "amtsylt", stadt: "Amt Landschaft Sylt", kommune: "Amt Landschaft Sylt" },
      { slug: "gemeindesylt", stadt: "Gemeinde Sylt", kommune: "Gemeinde Sylt" },
    ];
    expect(countKommunen(recs)).toBe(4);
  });
});

describe("keepGremiumFilter", () => {
  const cityBySlug = { musterstadt: "Musterstadt", melle: "Melle" };
  const known = (id: string) =>
    ["musterstadt:42", "melle:7"].includes(id);

  it("verwirft eine leere Auswahl", () => {
    expect(keepGremiumFilter("", new Set(), cityBySlug, known)).toBe(false);
  });

  it("verwirft eine unbekannte Id", () => {
    expect(
      keepGremiumFilter("musterstadt:999", new Set(), cityBySlug, known)
    ).toBe(false);
  });

  it("behält ein bekanntes Gremium, wenn keine Stadt gewählt ist (auch ohne aktuelle Vorlage)", () => {
    expect(keepGremiumFilter("musterstadt:42", new Set(), cityBySlug, known)).toBe(
      true
    );
  });

  it("behält ein Gremium, dessen Kommune mit ausgewählt ist", () => {
    expect(
      keepGremiumFilter("melle:7", new Set(["Melle"]), cityBySlug, known)
    ).toBe(true);
  });

  it("verwirft ein Gremium, dessen Kommune nicht in der Stadt-Auswahl liegt", () => {
    expect(
      keepGremiumFilter("melle:7", new Set(["Musterstadt"]), cityBySlug, known)
    ).toBe(false);
  });
});

describe("recordHasOcrDoc", () => {
  const A = "https://storage.googleapis.com/example-ratsmonitor-data/ahornfeld/vorlagen/BV-2026-006/00_vorlage.pdf";
  const B = "https://storage.googleapis.com/example-ratsmonitor-data/ahornfeld/vorlagen/BV-2026-006/01_Antrag.pdf";
  const C = "https://storage.googleapis.com/example-ratsmonitor-data/melle/vorlagen/42/00_vorlage.pdf";

  it("true, wenn ein dokumente[].url im OCR-Set liegt", () => {
    const rec = { dokumente: [{ url: A }, { url: B }] };
    expect(recordHasOcrDoc(rec, new Set([B]))).toBe(true);
  });

  it("true, wenn die pdf_view_url im OCR-Set liegt (auch ohne dokumente)", () => {
    expect(recordHasOcrDoc({ pdf_view_url: A }, new Set([A]))).toBe(true);
  });

  it("false, wenn keine URL der Vorlage im OCR-Set liegt", () => {
    const rec = { pdf_view_url: A, dokumente: [{ url: B }] };
    expect(recordHasOcrDoc(rec, new Set([C]))).toBe(false);
  });

  it("false bei leerem OCR-Set", () => {
    expect(recordHasOcrDoc({ pdf_view_url: A, dokumente: [{ url: B }] }, new Set())).toBe(false);
  });

  it("ignoriert null/fehlende URLs robust", () => {
    const rec = { pdf_view_url: null, dokumente: [{ url: null }, {}] };
    expect(recordHasOcrDoc(rec, new Set([A]))).toBe(false);
    expect(recordHasOcrDoc({}, new Set([A]))).toBe(false);
  });
});

describe("recordMatchesText", () => {
  const rec = {
    slug: "melle",
    stadt: "Melle",
    betreff: "Neubau der Kita am Stadtpark",
    vorlagennummer: "VL/2026/042",
  };

  it("matcht auf den Betreff (Query bereits kleingeschrieben)", () => {
    expect(recordMatchesText(rec, "kita")).toBe(true);
  });

  it("matcht auf die Vorlagennummer", () => {
    expect(recordMatchesText(rec, "vl/2026/042")).toBe(true);
  });

  it("matcht auf die Stadt-Facette (inkl. Bersenbrück-Split)", () => {
    expect(recordMatchesText(rec, "melle")).toBe(true);
    const bb = { slug: "bersenbrueck", kommune: "Gemeinde Rieste" };
    expect(recordMatchesText(bb, "samtgemeinde")).toBe(true);
  });

  it("false, wenn der Query in keinem Feld vorkommt", () => {
    expect(recordMatchesText(rec, "haushaltsplan")).toBe(false);
  });

  it("matcht schreibweisen-tolerant: Kompositum / Bindestrich / Leerzeichen", () => {
    // Jede der drei Eingabe-Schreibweisen findet jede der drei Titel-Schreibweisen.
    const titel = [
      { betreff: "Straßenbenennungen im Ostviertel" },
      { betreff: "Erschließung Ost-Viertel" },
      { betreff: "Das Ost Viertel als Quartier" },
    ];
    for (const record of titel) {
      expect(recordMatchesText(record, "ostviertel")).toBe(true);
      expect(recordMatchesText(record, "ost-viertel")).toBe(true);
      expect(recordMatchesText(record, "ost viertel")).toBe(true);
    }
  });

  it("mehrere Terme matchen feld-übergreifend als UND", () => {
    // Wie die FTS-Suche: "melle kita" = beide Terme müssen irgendwo stehen.
    expect(recordMatchesText(rec, "melle kita")).toBe(true);
    expect(recordMatchesText(rec, "melle haushalt")).toBe(false);
  });

  it("leerer Query matcht immer (keine Textbedingung)", () => {
    expect(recordMatchesText(rec, "")).toBe(true);
  });

  it("robust gegen fehlende Felder", () => {
    expect(recordMatchesText({ slug: "melle" }, "kita")).toBe(false);
    expect(recordMatchesText({}, "")).toBe(true);
  });
});

describe("searchTier", () => {
  const rec = {
    slug: "melle",
    stadt: "Melle",
    betreff: "Neubau der Kita am Stadtpark",
    vorlagennummer: "VL/2026/042",
  };

  it("Tier 0 für einen Metadaten-Treffer (Titel/Nummer/Stadt)", () => {
    expect(searchTier(rec, "kita")).toBe(0);
    expect(searchTier(rec, "vl/2026/042")).toBe(0);
    expect(searchTier(rec, "melle")).toBe(0);
  });

  it("Tier 1, wenn der Begriff in keinem Metadaten-Feld steht (nur-Volltext-Treffer)", () => {
    expect(searchTier(rec, "klimaschutz")).toBe(1);
  });

  it("leerer Query -> Tier 0 (keine Priorisierung ohne Suche)", () => {
    expect(searchTier(rec, "")).toBe(0);
  });
});

describe("facetCounts", () => {
  type R = { stadt: string; art: string };
  const recs: R[] = [
    { stadt: "Musterstadt", art: "Antrag" },
    { stadt: "Musterstadt", art: "Mitteilung" },
    { stadt: "Melle", art: "Antrag" },
  ];

  it("zählt Records gruppiert nach dem Facetten-Key", () => {
    const c = facetCounts(recs, {}, "", (r) => r.stadt);
    expect(c.get("Musterstadt")).toBe(2);
    expect(c.get("Melle")).toBe(1);
  });

  it("wendet fremde Prädikate an, ignoriert aber das eigene (skip)", () => {
    const preds = {
      art: (r: R) => r.art === "Antrag",
      stadt: (r: R) => r.stadt === "Melle",
    };
    // Für die Stadt-Facette: Art-Filter (Antrag) greift, eigener Stadt-Filter nicht.
    // -> Osnabrück/Antrag (1) + Melle/Antrag (1); Mitteilung fällt raus.
    const c = facetCounts(recs, preds, "stadt", (r) => r.stadt);
    expect(c.get("Musterstadt")).toBe(1);
    expect(c.get("Melle")).toBe(1);
  });

  it("überspringt mehrere benannte Prädikate, wenn skip ein Array ist", () => {
    const preds = {
      art: (r: R) => r.art === "Antrag",
      stadt: (r: R) => r.stadt === "Melle",
    };
    // skip = [stadt, art] -> beide ignoriert, alle drei Records zählen mit.
    const c = facetCounts(recs, preds, ["stadt", "art"], (r) => r.stadt);
    expect(c.get("Musterstadt")).toBe(2);
    expect(c.get("Melle")).toBe(1);
  });

  it("zählt bei mehreren Keys je Record jeden Key genau einmal (Gremien-Fall)", () => {
    const beratungen = [
      { g: ["Rat", "Bauausschuss", "Rat"] }, // Rat doppelt -> nur einmal
      { g: ["Rat"] },
    ];
    const c = facetCounts(beratungen, {}, "", (r) => r.g);
    expect(c.get("Rat")).toBe(2);
    expect(c.get("Bauausschuss")).toBe(1);
  });

  it("ignoriert null/leere Keys (Record trägt zu keiner Option bei)", () => {
    const recs2 = [{ k: "A" }, { k: "" }, { k: null }, {}];
    const c = facetCounts(
      recs2,
      {},
      "",
      (r: { k?: string | null }) => r.k
    );
    expect(c.get("A")).toBe(1);
    expect([...c.keys()]).toEqual(["A"]);
  });
});

describe("stadtFacetForName / memberFacetForName", () => {
  it("hebt eine Mitgliedsgemeinde auf die Samtgemeinde", () => {
    expect(stadtFacetForName("Gemeinde Berge")).toBe("Samtgemeinde Fürstenau");
    expect(memberFacetForName("Gemeinde Berge")).toBe("Gemeinde Berge");
  });

  it("behandelt den Sonderfall Bersenbrück", () => {
    // Der Portal-Stadt-Wert heißt schlicht "Bersenbrück", in der Member-Liste
    // steht aber "Stadt Bersenbrück".
    expect(stadtFacetForName("Bersenbrück")).toBe("Samtgemeinde Bersenbrück");
    expect(memberFacetForName("Bersenbrück")).toBe("Stadt Bersenbrück");
  });

  it("lässt eine gewöhnliche Stadt unangetastet", () => {
    expect(stadtFacetForName("Melle")).toBe("Melle");
    expect(memberFacetForName("Melle")).toBeNull();
  });

  it("verwechselt Neuenkirchen-Talfeld nicht mit der Samtgemeinde Neuenkirchen", () => {
    expect(stadtFacetForName("Neuenkirchen-Talfeld")).toBe("Neuenkirchen-Talfeld");
    expect(memberFacetForName("Neuenkirchen-Talfeld")).toBeNull();
  });
});
