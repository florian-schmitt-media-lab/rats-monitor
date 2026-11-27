import { describe, it, expect } from "vitest";
import { type FilterState, DEFAULT_FILTERS } from "./url-state";
import { describeFilters } from "./feedback-context";

const state = (over: Partial<FilterState> = {}): FilterState => ({
  ...DEFAULT_FILTERS,
  ...over,
});

describe("describeFilters", () => {
  it("liefert für den Default-Zustand eine leere Liste (keine Filter aktiv)", () => {
    expect(describeFilters(DEFAULT_FILTERS)).toEqual([]);
  });

  it("beschreibt die (vereinheitlichte) Suche", () => {
    expect(describeFilters(state({ q: "Bebauungsplan" }))).toContain(
      "Suche: „Bebauungsplan“"
    );
  });

  it("erzeugt ohne Suchbegriff keine Such-Zeile", () => {
    expect(describeFilters(state({ q: "   " }))).toEqual([]);
  });

  it("listet ausgewählte Städte komma-getrennt", () => {
    expect(describeFilters(state({ staedte: ["Melle", "Musterstadt"] }))).toContain(
      "Städte: Melle, Musterstadt"
    );
  });

  it("listet die Einzelgemeinde-Verfeinerung einer Samtgemeinde", () => {
    expect(
      describeFilters(state({ gemeinden: ["Gemeinde Rieste", "Stadt Bersenbrück"] }))
    ).toContain("Gemeinden: Gemeinde Rieste, Stadt Bersenbrück");
  });

  it("listet ausgewählte Vorlagenarten", () => {
    expect(describeFilters(state({ arten: ["Antrag", "Anfrage"] }))).toContain(
      "Vorlagenarten: Antrag, Anfrage"
    );
  });

  it("listet gewählte Sitzungsdokument-Doktypen mit lesbarem Label", () => {
    expect(
      describeFilters(state({ sdok: ["protokoll", "beschlussuebersicht"] }))
    ).toContain("Sitzungsdokumente: Protokoll, Beschlussübersicht");
  });

  it("reicht unbekannte Doktyp-Werte unverändert durch", () => {
    expect(describeFilters(state({ sdok: ["xyz"] }))).toContain(
      "Sitzungsdokumente: xyz"
    );
  });

  it("nennt die Dienststelle", () => {
    expect(describeFilters(state({ dst: "Fachbereich Umwelt" }))).toContain(
      "Dienststelle: Fachbereich Umwelt"
    );
  });

  it("zeigt für das Gremium das lesbare Label statt der ID", () => {
    const lines = describeFilters(state({ gremiumId: "musterstadt:42" }), {
      gremiumLabel: "Rat der Stadt",
    });
    expect(lines).toContain("Gremium: Rat der Stadt");
  });

  it("fällt beim Gremium auf die ID zurück, wenn kein Label bekannt ist", () => {
    expect(describeFilters(state({ gremiumId: "musterstadt:42" }))).toContain(
      "Gremium: musterstadt:42"
    );
  });

  it("formatiert einen offenen Zeitraum ab-Datum lesbar", () => {
    expect(describeFilters(state({ mfrom: "2025-01" }))).toContain(
      "Zeitraum: ab Jan 2025"
    );
  });

  it("formatiert einen offenen Zeitraum bis-Datum lesbar", () => {
    expect(describeFilters(state({ mto: "2025-03" }))).toContain(
      "Zeitraum: bis Mär 2025"
    );
  });

  it("formatiert einen geschlossenen Zeitraum lesbar", () => {
    expect(
      describeFilters(state({ mfrom: "2025-01", mto: "2025-03" }))
    ).toContain("Zeitraum: Jan 2025 – Mär 2025");
  });

  it("gibt tagesgenaue Grenzen (Kalender-Datepicker) tagesgenau wieder", () => {
    expect(
      describeFilters(state({ mfrom: "2025-01-15", mto: "2025-03-20" }))
    ).toContain("Zeitraum: 15.01.2025 – 20.03.2025");
    // gemischt: tagesgenaues Von, monatsgenaues Bis
    expect(describeFilters(state({ mfrom: "2025-01-15" }))).toContain(
      "Zeitraum: ab 15.01.2025"
    );
  });

  it("nennt eine vom Default abweichende Sortierung", () => {
    expect(describeFilters(state({ sort: "date_asc" }))).toContain(
      "Sortierung: Datum (älteste zuerst)"
    );
  });

  it("nennt die Default-Sortierung nicht", () => {
    expect(describeFilters(state({ sort: "date_desc" }))).toEqual([]);
  });

  it("nennt den OCR-Filter", () => {
    expect(describeFilters(state({ ocr: true }))).toContain(
      "Nur per OCR durchsuchbare Dokumente"
    );
  });
});

describe("Beschluss-Status in der Feedback-Beschreibung", () => {
  it("nennt Ergebnis und Abstimmung in Klartext", () => {
    const zeilen = describeFilters(state({
      status: ["angenommen", "geplant"],
      mehrheit: ["einstimmig"],
    }));
    expect(zeilen).toContain("Beschluss-Status: angenommen, noch nicht beraten");
    expect(zeilen).toContain("Abstimmung: einstimmig");
  });

  it("schweigt, wenn die Facette nicht benutzt wurde", () => {
    expect(describeFilters(DEFAULT_FILTERS).join("|")).not.toContain("Beschluss-Status");
  });
});
