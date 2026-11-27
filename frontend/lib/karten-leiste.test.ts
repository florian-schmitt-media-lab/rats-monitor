import { describe, expect, it } from "vitest";
import { extraLabel, leisteKlassen, leisteKlebt, pdfKnopfLabel } from "./karten-leiste";

describe("leisteKlebt", () => {
  it("liegt die Leiste im Fluss direkt unter ihrer Marke, klebt sie nicht", () => {
    expect(leisteKlebt({ markeUnten: 412, leisteOben: 412 })).toBe(false);
  });

  it("ist die Marke über die Leiste hinaus weggescrollt, klebt die Leiste", () => {
    expect(leisteKlebt({ markeUnten: -230, leisteOben: 59.4 })).toBe(true);
  });

  it("Rundungsreste unter einem Pixel zählen nicht als Kleben", () => {
    expect(leisteKlebt({ markeUnten: 411.6, leisteOben: 412 })).toBe(false);
  });
});

describe("pdfKnopfLabel", () => {
  it("eine Vorlage heißt Vorlage", () => {
    expect(pdfKnopfLabel({ art: "vorlage", doktyp: "Beschlussvorlage" })).toBe("Vorlage (PDF)");
  });

  it("ein Sitzungsdokument trägt seinen Doktyp", () => {
    expect(pdfKnopfLabel({ art: "sitzungsdokument", doktyp: "Niederschrift" })).toBe(
      "Niederschrift (PDF)"
    );
  });
});

describe("extraLabel", () => {
  it("nennt Anlagen und Beratungsfolge", () => {
    expect(extraLabel(2, true)).toBe("2 Anlagen · Beratungsfolge");
  });

  it("eine einzelne Anlage steht im Singular", () => {
    expect(extraLabel(1, false)).toBe("1 Anlage");
  });

  it("nur Beratungsfolge", () => {
    expect(extraLabel(0, true)).toBe("Beratungsfolge");
  });

  it("ohne beides gibt es keinen Knopf", () => {
    expect(extraLabel(0, false)).toBeNull();
  });
});

describe("leisteKlassen", () => {
  it("zu: keine Klasse, auch wenn noch ein alter Klebe-Messwert steht", () => {
    expect(leisteKlassen({ pdfOpen: false, extraOffen: false, klebt: true })).toBe("");
  });

  it("PDF offen und geklebt: aufgeklappt, angeheftet, Kompaktzeile", () => {
    expect(leisteKlassen({ pdfOpen: true, extraOffen: false, klebt: true })).toBe(
      " is-expanded leiste-angeheftet leiste-klebt"
    );
  });

  it("nur Anlagen/Beratungsfolge offen und geklebt: angeheftet, aber ohne Kompaktzeile", () => {
    expect(leisteKlassen({ pdfOpen: false, extraOffen: true, klebt: true })).toBe(
      " is-expanded leiste-angeheftet"
    );
  });

  it("aufgeklappt, aber noch im Kartenfluss: nur aufgeklappt", () => {
    expect(leisteKlassen({ pdfOpen: true, extraOffen: true, klebt: false })).toBe(" is-expanded");
  });
});
