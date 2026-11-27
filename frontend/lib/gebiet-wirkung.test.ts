import { describe, it, expect } from "vitest";
import { ohneVorlagenSatz, summiereWirkung, wirkungProKommune } from "./gebiet-wirkung";
import { gemeindeSchluessel } from "./preferences";

const HEUTE = "2026-08-11";
const LINDENTAL = "Samtgemeinde Lindental";

const v = (slug: string, stadt: string, freigabedatum: string) => ({
  slug,
  stadt,
  freigabedatum,
});

const s = (slug: string, stadt: string, gremium: string, sitzungsdatum: string) => ({
  slug,
  stadt,
  gremium,
  sitzungsdatum,
});

describe("wirkungProKommune", () => {
  it("zählt nur Dokumente der letzten 12 Monate", () => {
    const explorer = [
      v("melle", "Melle", "2026-08-01"),
      v("melle", "Melle", "2025-08-12"), // genau im Fenster (Grenztag)
      v("melle", "Melle", "2025-08-10"), // knapp davor
    ];
    const w = wirkungProKommune(explorer, [], HEUTE);
    expect(w["Melle"].dokumente).toBe(2);
  });

  it("zählt die letzten 30 Tage getrennt", () => {
    const explorer = [
      v("melle", "Melle", "2026-08-10"),
      v("melle", "Melle", "2026-07-13"), // genau 29 Tage her
      v("melle", "Melle", "2026-06-01"),
    ];
    expect(wirkungProKommune(explorer, [], HEUTE)["Melle"].letzte30).toBe(2);
  });

  it("ignoriert Einträge ohne Freigabedatum", () => {
    const explorer = [{ slug: "melle", stadt: "Melle", freigabedatum: null }];
    expect(wirkungProKommune(explorer, [], HEUTE)["Melle"]?.dokumente ?? 0).toBe(0);
  });

  it("führt Samtgemeinde und Mitgliedsgemeinde getrennt", () => {
    const explorer = [
      { ...v("fuerstenau", "Fürstenau", "2026-08-01"), kommune: "Gemeinde Berge" },
      { ...v("fuerstenau", "Fürstenau", "2026-08-01"), kommune: "Gemeinde Bippen" },
    ];
    const w = wirkungProKommune(explorer, [], HEUTE);
    // Die Top-Facette trägt beide, jeder gemeinde:-Schlüssel nur seinen eigenen.
    expect(w["Samtgemeinde Fürstenau"].dokumente).toBe(2);
    expect(w[gemeindeSchluessel("Gemeinde Berge")].dokumente).toBe(1);
    expect(w[gemeindeSchluessel("Gemeinde Bippen")].dokumente).toBe(1);
  });

  it("zählt Gremien mit Sitzungskalender einmal je Name", () => {
    const sitzungen = [
      s("melle", "Melle", "Rat", "2026-09-01"),
      s("melle", "Melle", "Rat", "2026-05-01"),
      s("melle", "Melle", "Bauausschuss", "2026-05-01"),
    ];
    expect(wirkungProKommune([], sitzungen, HEUTE)["Melle"].gremien).toBe(2);
  });

  it("zählt ein Gremium ohne Sitzung im Fenster nicht", () => {
    const sitzungen = [s("melle", "Melle", "Altausschuss", "2021-01-01")];
    expect(wirkungProKommune([], sitzungen, HEUTE)["Melle"]?.gremien ?? 0).toBe(0);
  });

  it("zählt künftige Sitzungen mit", () => {
    const sitzungen = [s("melle", "Melle", "Rat", "2027-01-01")];
    expect(wirkungProKommune([], sitzungen, HEUTE)["Melle"].gremien).toBe(1);
  });
});

describe("summiereWirkung", () => {
  const index = {
    Melle: { dokumente: 100, letzte30: 30, sitzungsdokumente: 0, gremien: 5 },
    Musterstadt: { dokumente: 400, letzte30: 60, sitzungsdokumente: 0, gremien: 12 },
    [LINDENTAL]: { dokumente: 200, letzte30: 15, sitzungsdokumente: 0, gremien: 8 },
    [gemeindeSchluessel("Probehain")]: { dokumente: 60, letzte30: 6, sitzungsdokumente: 0, gremien: 2 },
    [gemeindeSchluessel("Eichendorf")]: { dokumente: 90, letzte30: 9, sitzungsdokumente: 0, gremien: 3 },
  };
  const mitgliederVon = (top: string) =>
    top === LINDENTAL ? ["Probehain", "Eichendorf"] : [];
  const alle = ["Melle", "Musterstadt", LINDENTAL];

  it("summiert die gewählten Kommunen", () => {
    const out = summiereWirkung(index, new Set(["Melle", "Musterstadt"]), alle, mitgliederVon);
    // 500 in 12 Monaten = 1,4 pro Tag; die 90 der letzten 30 Tage reisen als
    // Rohzahl mit, gehen aber NICHT in den Schnitt ein.
    expect(out).toEqual({
      kommunen: 2, dokumente: 500, proTag: 1.4, letzte30: 90,
      letzte30ProTag: 3, gremien: 17,
    });
  });

  it("nimmt bei null alles", () => {
    const out = summiereWirkung(index, null, alle, mitgliederVon);
    expect(out.kommunen).toBe(3);
    expect(out.dokumente).toBe(700);
  });

  it("rechnet bei leerer Auswahl mit null", () => {
    expect(summiereWirkung(index, new Set(), alle, mitgliederVon)).toEqual({
      kommunen: 0,
      dokumente: 0,
      proTag: 0,
      letzte30: 0,
      letzte30ProTag: 0,
      gremien: 0,
    });
  });

  it("nimmt bei gewählter Samtgemeinde deren Gesamtzahl, nicht die Mitglieder", () => {
    const out = summiereWirkung(index, new Set([LINDENTAL]), alle, mitgliederVon);
    expect(out.dokumente).toBe(200);
    expect(out.gremien).toBe(8);
  });

  it("summiert einzeln gewählte Mitgliedsgemeinden", () => {
    const gebiet = new Set([gemeindeSchluessel("Probehain")]);
    const out = summiereWirkung(index, gebiet, alle, mitgliederVon);
    expect(out).toEqual({
      kommunen: 1, dokumente: 60, proTag: 0.2, letzte30: 6,
      letzte30ProTag: 0.2, gremien: 2,
    });
  });

  it("rechnet den Schnitt über 12 Monate, nicht über die letzten 30 Tage", () => {
    // Der Kern der Sache: Kommunalpolitik hat eine Sommerpause. Im Juli 2026
    // lagen 15 Vorlagen gegen 428 im Juni. Über 30 Tage gemessen fiele dieselbe
    // Auswahl von „14 pro Tag" auf „1" — ohne dass sich am Gebiet etwas
    // geändert hätte.
    const idx = { A: { dokumente: 3650, letzte30: 15, sitzungsdokumente: 0, gremien: 0 } };
    const out = summiereWirkung(idx, new Set(["A"]), ["A"], () => []);
    expect(out.proTag).toBe(10);
    expect(out.letzte30).toBe(15);
  });

  it("rundet auf eine Nachkommastelle", () => {
    // Ganzzahlig gerundet stünde bei einer kleinen Gemeinde „0 pro Tag" — was
    // wie „hier passiert nichts" liest, obwohl es 60 Vorlagen im Jahr sind.
    const idx = { A: { dokumente: 60, letzte30: 0, sitzungsdokumente: 0, gremien: 0 } };
    expect(summiereWirkung(idx, new Set(["A"]), ["A"], () => []).proTag).toBe(0.2);
  });

  it("verträgt eine Kommune ohne Aggregat", () => {
    const out = summiereWirkung({}, new Set(["Melle"]), ["Melle"], () => []);
    expect(out).toEqual({
      kommunen: 1, dokumente: 0, proTag: 0, letzte30: 0,
      letzte30ProTag: 0, gremien: 0,
    });
  });
});

describe("letzte30ProTag", () => {
  it("gibt die letzten 30 Tage in DERSELBEN Einheit wie den Schnitt", () => {
    // Vorher stand neben „8,9 pro Tag" die Rohzahl „18" — zwei verschiedene
    // Einheiten nebeneinander lesen sich wie ein Widerspruch. Beide Zahlen
    // müssen „pro Tag" sein, damit der Vergleich stimmt.
    const index = { Melle: { dokumente: 3650, letzte30: 18, sitzungsdokumente: 0, gremien: 1 } };
    const out = summiereWirkung(index, null, ["Melle"], () => []);

    expect(out.proTag).toBe(10);
    expect(out.letzte30ProTag).toBe(0.6);
  });

  it("rundet wie der Schnitt auf eine Nachkommastelle", () => {
    const index = { Melle: { dokumente: 0, letzte30: 100, sitzungsdokumente: 0, gremien: 0 } };
    const out = summiereWirkung(index, null, ["Melle"], () => []);

    expect(out.letzte30ProTag).toBe(3.3);
  });
});

describe("Sitzungsdokumente", () => {
  it("zählt die Dokumente der Sitzungen im Fenster", () => {
    const sitzungen = [
      {
        slug: "probemark",
        stadt: "Amt Probemark",
        gremium: "Gemeindevertretung Probemark",
        sitzungsdatum: "2026-08-01",
        dokumente: [{ url: "a" }, { url: "b" }],
      },
    ];
    expect(wirkungProKommune([], sitzungen, HEUTE)["Amt Probemark"].sitzungsdokumente).toBe(2);
  });
});

describe("ohneVorlagenSatz", () => {
  it("nennt die Sitzungsdokumente, wo keine Vorlage steht", () => {
    // Amt Probemark: 0 Vorlagen, 173 Sitzungsdokumente. Die nackte 0 in der Zeile
    // liest sich sonst als „hier ist nichts erfasst".
    const w = { dokumente: 0, letzte30: 0, sitzungsdokumente: 173, gremien: 20 };
    expect(ohneVorlagenSatz(w)).toBe("keine Vorlagen, 173 Sitzungsdokumente");
  });

  it("schweigt, wo Vorlagen stehen", () => {
    // Sonst stünde die Zeile an fast jeder Kachel und erklärte die Zahl
    // daneben ein zweites Mal.
    const w = { dokumente: 12, letzte30: 1, sitzungsdokumente: 400, gremien: 9 };
    expect(ohneVorlagenSatz(w)).toBeNull();
  });

  it("schweigt, wo auch keine Sitzungsdokumente stehen", () => {
    // Dann ist die 0 die ganze Wahrheit und braucht keine Fußnote.
    const w = { dokumente: 0, letzte30: 0, sitzungsdokumente: 0, gremien: 0 };
    expect(ohneVorlagenSatz(w)).toBeNull();
  });

  it("verträgt eine Kommune ohne Aggregat", () => {
    expect(ohneVorlagenSatz(undefined)).toBeNull();
  });

  it("setzt den Singular", () => {
    const w = { dokumente: 0, letzte30: 0, sitzungsdokumente: 1, gremien: 1 };
    expect(ohneVorlagenSatz(w)).toBe("keine Vorlagen, 1 Sitzungsdokument");
  });

  it("trennt Tausender", () => {
    const w = { dokumente: 0, letzte30: 0, sitzungsdokumente: 1234, gremien: 1 };
    expect(ohneVorlagenSatz(w)).toBe("keine Vorlagen, 1.234 Sitzungsdokumente");
  });
});
