import { describe, it, expect } from "vitest";
import { normalisiereTreffer } from "./abo";
import { entzitiert, trefferDoktypLabel, trefferStellen, trefferTitel, zitatEtikett } from "./abo-treffer";
import { ZITAT_ETIKETT, ZITAT_UNGEPRUEFT } from "./meldungen";

const treffer = (roh: Record<string, unknown>) => normalisiereTreffer(roh);

// Dieselben Fälle prüft der Python-Zwilling `abo_treffer.entzitiert`.
describe("entzitiert", () => {
  it.each([
    ["„Punkt Ö 9. Sanierung“", "Punkt Ö 9. Sanierung"],
    ["„Punkt Ö 9. Sanierung\"", "Punkt Ö 9. Sanierung"],
    ["\"Punkt Ö 9. Sanierung\"", "Punkt Ö 9. Sanierung"],
    ["“Punkt Ö 9. Sanierung”", "Punkt Ö 9. Sanierung"],
    ["»Punkt Ö 9. Sanierung«", "Punkt Ö 9. Sanierung"],
    ["‚Punkt Ö 9. Sanierung‘", "Punkt Ö 9. Sanierung"],
    ["'Punkt Ö 9. Sanierung'", "Punkt Ö 9. Sanierung"],
  ])("entfernt das äußere Paar %s", (roh, erwartet) => {
    expect(entzitiert(roh)).toBe(erwartet);
  });

  it("entfernt verschachtelte Paare wiederholt", () => {
    expect(entzitiert("„„Punkt Ö 9. Sanierung““")).toBe("Punkt Ö 9. Sanierung");
    expect(
      entzitiert("„\"46. Änderung 'Windenergie' ... erneuter Einleitungsbeschluss\"“"),
    ).toBe("46. Änderung 'Windenergie' ... erneuter Einleitungsbeschluss");
  });

  it("lässt innere Zitate stehen", () => {
    expect(entzitiert("Er sagte „ja“ dazu")).toBe("Er sagte „ja“ dazu");
  });

  it("reißt kein Zitat auf, das am Rand beginnt oder endet", () => {
    // Das Zeichen am Rand gehört hier zu einem inneren Zitat, nicht um den Text.
    expect(entzitiert("„Ja“ sagte die Verwaltung")).toBe("„Ja“ sagte die Verwaltung");
    expect(entzitiert("Die Verwaltung sagte „ja“")).toBe("Die Verwaltung sagte „ja“");
    expect(entzitiert("„Ja“ sagte sie, „nein“")).toBe("„Ja“ sagte sie, „nein“");
  });

  it("lässt ein Apostroph am Ende stehen", () => {
    expect(entzitiert("Antrag von Klaus’")).toBe("Antrag von Klaus’");
    expect(entzitiert("Antrag von Klaus'")).toBe("Antrag von Klaus'");
  });

  it("entfernt ein einzelnes führendes oder abschließendes Zeichen", () => {
    expect(entzitiert("„abgeschnittenes Zitat …")).toBe("abgeschnittenes Zitat …");
    expect(entzitiert("abgeschnittenes Zitat“")).toBe("abgeschnittenes Zitat");
  });

  it("trimmt und ist idempotent", () => {
    const einmal = entzitiert("  „ Text mit Rand “  ");
    expect(einmal).toBe("Text mit Rand");
    expect(entzitiert(einmal)).toBe(einmal);
  });

  it("macht aus Leerem und reinen Zeichen einen Leerstring", () => {
    expect(entzitiert("")).toBe("");
    expect(entzitiert("  ")).toBe("");
    expect(entzitiert("„“")).toBe("");
    expect(entzitiert(undefined as unknown as string)).toBe("");
  });
});

describe("trefferTitel", () => {
  it("nimmt den sprechenden Titel des Dienstes", () => {
    expect(
      trefferTitel(treffer({ titel: "Protokoll: Rat der Stadt, 03.08.2026", betreff: "Rat der Stadt" })),
    ).toBe("Protokoll: Rat der Stadt, 03.08.2026");
  });
  it("fällt im Altbestand auf den Betreff zurück", () => {
    expect(trefferTitel(treffer({ betreff: "Sanierung Freibad" }))).toBe("Sanierung Freibad");
  });
  it("sagt „Ohne Betreff“, wenn beides fehlt", () => {
    expect(trefferTitel(treffer({}))).toBe("Ohne Betreff");
  });
});

describe("trefferDoktypLabel", () => {
  it("nimmt das Label des Dienstes", () => {
    expect(trefferDoktypLabel(treffer({ doktyp_label: "Beschlussvorlage", doktyp: "vorlage" }))).toBe(
      "Beschlussvorlage",
    );
  });
  it("übersetzt den Doktyp eines Sitzungsdokuments", () => {
    expect(trefferDoktypLabel(treffer({ doktyp: "beschlussuebersicht" }))).toBe("Beschlussübersicht");
    expect(trefferDoktypLabel(treffer({ doktyp: "protokoll" }))).toBe("Protokoll");
  });
  it("nimmt bei Vorlagen die Vorlagenart", () => {
    expect(trefferDoktypLabel(treffer({ doktyp: "vorlage", vorlagenart: "Antrag" }))).toBe("Antrag");
  });
  it("kennt die Vorlagen-Doktypen des Abos wie der Python-Zwilling", () => {
    expect(trefferDoktypLabel(treffer({ doktyp: "vorlage" }))).toBe("Vorlage");
  });
  it("zeigt einen unbekannten Doktyp roh statt ihn zu verschweigen", () => {
    expect(trefferDoktypLabel(treffer({ doktyp: "sonderdruck" }))).toBe("sonderdruck");
  });
  it("bleibt leer, wenn nichts bekannt ist", () => {
    expect(trefferDoktypLabel(treffer({}))).toBe("");
  });
});

describe("trefferStellen", () => {
  it("nimmt die Stellen des Inhaltsauszugs", () => {
    const t = treffer({
      begruendung: "Passt zum Thema Freibad.",
      fundstelle: "Sanierung des Freibads",
      inhalt: {
        version: 1,
        stellen: [
          { top: "TOP 4", zusammenfassung: "Der Rat beschließt die Sanierung.", zitat: "„Die Sanierung wird beschlossen.“" },
          { top: "TOP 9", zusammenfassung: "Die Kosten steigen.", zitat: "" },
        ],
      },
    });
    expect(trefferStellen(t)).toEqual([
      { top: "TOP 4", zusammenfassung: "Der Rat beschließt die Sanierung.", zitat: "Die Sanierung wird beschlossen." },
      { top: "TOP 9", zusammenfassung: "Die Kosten steigen.", zitat: "" },
    ]);
  });

  it("fällt im Altbestand auf Begründung und entzitierte Fundstelle zurück", () => {
    const t = treffer({ begruendung: "Passt zum Thema Freibad.", fundstelle: "„„Punkt Ö 9. Sanierung““" });
    expect(trefferStellen(t)).toEqual([
      { top: "", zusammenfassung: "Passt zum Thema Freibad.", zitat: "Punkt Ö 9. Sanierung", geprueft: false },
    ]);
  });

  it("fällt auch bei leerem Inhaltsauszug zurück", () => {
    const t = treffer({ begruendung: "Passt.", fundstelle: "Zitat", inhalt: { version: 1, stellen: [] } });
    expect(trefferStellen(t)).toEqual([{ top: "", zusammenfassung: "Passt.", zitat: "Zitat", geprueft: false }]);
  });

  it("zeigt kein Zitat, das nicht wörtlich im Dokument steht", () => {
    const t = treffer({ begruendung: "Passt.", fundstelle: "erfunden", fundstelle_geprueft: false });
    expect(trefferStellen(t)).toEqual([{ top: "", zusammenfassung: "Passt.", zitat: "", geprueft: false }]);
  });

  it("zeigt ein geprüftes Zitat", () => {
    const t = treffer({ begruendung: "Passt.", fundstelle: "echt", fundstelle_geprueft: true });
    expect(trefferStellen(t)[0].zitat).toBe("echt");
    expect(zitatEtikett(trefferStellen(t)[0])).toBe(ZITAT_ETIKETT);
  });

  it("nennt eine ungeprüfte Fundstelle nicht wörtlich", () => {
    // Altbestand, Vorschau, Treffer ohne Volltext: niemand hat das Zitat
    // gegen das Dokument geprüft (Zwilling von abo_mail.ZITAT_UNGEPRUEFT).
    const [stelle] = trefferStellen(treffer({ begruendung: "Passt.", fundstelle: "vielleicht" }));
    expect(stelle.zitat).toBe("vielleicht");
    expect(zitatEtikett(stelle)).toBe(ZITAT_UNGEPRUEFT);
  });

  it("nennt die Zitate des Inhaltsauszugs wörtlich (dort geprüft)", () => {
    expect(zitatEtikett({ top: "", zusammenfassung: "x", zitat: "y" })).toBe(ZITAT_ETIKETT);
  });

  it("ist leer ohne Begründung und ohne Inhalt", () => {
    expect(trefferStellen(treffer({ fundstelle: "nur ein Zitat" }))).toEqual([]);
    expect(trefferStellen(treffer({}))).toEqual([]);
  });
});
