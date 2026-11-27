import { describe, it, expect } from "vitest";
import {
  hatAenderung,
  satzWurdeNichtFortgeschrieben,
  speichernMoeglich,
  uebernimmModellTitel,
  type ThemaStand,
} from "./themen-bearbeiten";
import { normalisiereRegel } from "./abo";

const REGEL = normalisiereRegel({
  titel: "Freibad Fürstenau",
  slugs: ["fuerstenau"],
  orte: ["fürstenau"],
  any_of: [["freibad"]],
  not: [],
  satz: "Was wird aus dem Freibad in Fürstenau?",
});

const STAND: ThemaStand = {
  satz: "Was wird aus dem Freibad in Fürstenau?",
  titel: "Freibad Fürstenau",
  rhythmus: "woechentlich",
  regel: REGEL,
};

describe("uebernimmModellTitel", () => {
  it("folgt dem Modell, solange niemand das Feld angefasst hat", () => {
    // Nach dem Nachschärfen schlägt das Modell einen neuen Titel vor. Wer
    // seinen Titel nicht selbst getippt hat, bekommt den neuen zu sehen.
    expect(
      uebernimmModellTitel("Freibad Fürstenau", "Freibad Fürstenau", "Freibad ohne Hallenbad")
    ).toBe("Freibad ohne Hallenbad");
  });

  it("füllt ein leeres Feld", () => {
    expect(uebernimmModellTitel("   ", "Freibad Fürstenau", "Freibad ohne Hallenbad")).toBe(
      "Freibad ohne Hallenbad"
    );
  });

  it("lässt einen von Hand gesetzten Titel in Ruhe", () => {
    // Der Titel ist die Beschriftung in der Liste und im Mail-Betreff. Wer ihn
    // getippt hat, will ihn behalten, auch wenn die Regel danach umgebaut wird.
    expect(
      uebernimmModellTitel("Mein Badthema", "Freibad Fürstenau", "Freibad ohne Hallenbad")
    ).toBe("Mein Badthema");
  });

  it("behält den Handtitel auch bei leerem Modellvorschlag", () => {
    expect(uebernimmModellTitel("Mein Badthema", "Freibad Fürstenau", "  ")).toBe("Mein Badthema");
  });
});

describe("satzWurdeNichtFortgeschrieben", () => {
  it("meldet sich, wenn ein Änderungswunsch den Satz nicht erreicht hat", () => {
    // Der Satz ist die Grundlage, gegen die jedes Dokument geprüft wird.
    // Bleibt er trotz Wunsch stehen, sucht der Filter das Neue und das Urteil
    // wirft es wieder weg. Das muss man sehen, bevor man speichert.
    expect(satzWurdeNichtFortgeschrieben("alter Satz", "alter Satz", "Solar raus")).toBe(true);
  });

  it("schweigt, wenn der Satz mitgezogen ist", () => {
    expect(satzWurdeNichtFortgeschrieben("alter Satz", "neuer Satz", "Solar raus")).toBe(false);
  });

  it("schweigt ohne Änderungswunsch", () => {
    expect(satzWurdeNichtFortgeschrieben("alter Satz", "alter Satz", "")).toBe(false);
  });

  it("ignoriert reine Leerraum-Unterschiede", () => {
    expect(satzWurdeNichtFortgeschrieben("alter  Satz", " alter Satz ", "Solar raus")).toBe(true);
  });
});

describe("hatAenderung", () => {
  it("erkennt den unveränderten Stand", () => {
    expect(hatAenderung(STAND, { ...STAND })).toBe(false);
  });

  it("erkennt Titel, Rhythmus, Satz und Regel", () => {
    expect(hatAenderung(STAND, { ...STAND, titel: "Anders" })).toBe(true);
    expect(hatAenderung(STAND, { ...STAND, rhythmus: "taeglich" })).toBe(true);
    expect(hatAenderung(STAND, { ...STAND, satz: "Anderer Satz" })).toBe(true);
    expect(
      hatAenderung(STAND, {
        ...STAND,
        regel: { ...REGEL, any_of: [["freibad", "freizeitbad"]] },
      })
    ).toBe(true);
  });

  it("wertet einen anderen Begründungstext nicht als Änderung", () => {
    // Die Begründung erklärt die Regel, sie wirkt nicht. Sonst wäre der
    // Speichern-Knopf nach jedem Nachschärfen an, auch wenn nichts anders ist.
    expect(hatAenderung(STAND, { ...STAND, regel: { ...REGEL, begruendung: "anders" } })).toBe(
      false
    );
  });
});

describe("speichernMoeglich", () => {
  it("verlangt eine Änderung und eine Regel mit Begriffsgruppe", () => {
    expect(speichernMoeglich({ ausgang: STAND, aktuell: STAND, laufend: null })).toBe(false);
    expect(
      speichernMoeglich({
        ausgang: STAND,
        aktuell: { ...STAND, titel: "Anders" },
        laufend: null,
      })
    ).toBe(true);
  });

  it("sperrt bei leerem Titel und leerer Regel", () => {
    expect(
      speichernMoeglich({ ausgang: STAND, aktuell: { ...STAND, titel: "  " }, laufend: null })
    ).toBe(false);
    expect(
      speichernMoeglich({
        ausgang: STAND,
        aktuell: { ...STAND, regel: { ...REGEL, any_of: [] } },
        laufend: null,
      })
    ).toBe(false);
  });

  it("sperrt, solange etwas läuft", () => {
    expect(
      speichernMoeglich({
        ausgang: STAND,
        aktuell: { ...STAND, titel: "Anders" },
        laufend: { aktion: "entwurf" },
      })
    ).toBe(false);
  });
});
