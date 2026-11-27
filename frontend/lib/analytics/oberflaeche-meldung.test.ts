import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const gemeldet: { name: string; detail?: Record<string, unknown> }[] = [];
vi.mock("./tracker", () => ({
  trackFeature: (name: string, detail?: Record<string, unknown>) => gemeldet.push({ name, detail }),
}));

import {
  meldeKontakt,
  meldeGebiet,
  meldeThemenFilter,
  meldeThemenSuche,
  meldePdfSuche,
  meldeFundstellenSegment,
  meldeDossierReiter,
  meldeHeute,
  meldeKommuneWunsch,
  meldeGebietKarte,
  meldeGebietSuche,
  meldeGastGebiet,
} from "./oberflaeche-meldung";
import { FEATURE_REGISTRY } from "./registry";
import { SUCHE_RUHE_MS } from "./mandatstraeger-meldung";

beforeEach(() => {
  gemeldet.length = 0;
});

describe("meldeKontakt", () => {
  it("meldet die Art der Kontaktaufnahme, nie die Adresse", () => {
    meldeKontakt("email_kopiert");
    meldeKontakt("anruf");
    expect(gemeldet).toEqual([
      { name: "person_kontakt", detail: { aktion: "email_kopiert" } },
      { name: "person_kontakt", detail: { aktion: "anruf" } },
    ]);
  });
});

describe("meldeGastGebiet", () => {
  it("meldet Seite, Gebiet des Links und woher es kam, nie die Filter", () => {
    meldeGastGebiet("angezeigt", { seite: "personen", gebiet: "friesland", quelle: "abgeleitet" });
    meldeGastGebiet("zu_meinem_gebiet", { seite: "explorer", gebiet: "sh", quelle: "parameter" });
    expect(gemeldet).toEqual([
      { name: "gast_gebiet", detail: { aktion: "angezeigt", seite: "personen", gebiet: "friesland", quelle: "abgeleitet" } },
      { name: "gast_gebiet", detail: { aktion: "zu_meinem_gebiet", seite: "explorer", gebiet: "sh", quelle: "parameter" } },
    ]);
    expect(FEATURE_REGISTRY.gast_gebiet?.detail).toEqual(["aktion", "seite", "gebiet", "quelle"]);
  });
});

describe("meldeGebiet", () => {
  it("meldet die Aktion und das Gebiet als Slug", () => {
    meldeGebiet("schnellauswahl", "osnabrueck");
    meldeGebiet("keine", null);
    expect(gemeldet).toEqual([
      { name: "gebiet_geaendert", detail: { aktion: "schnellauswahl", gebiet: "osnabrueck" } },
      { name: "gebiet_geaendert", detail: { aktion: "keine" } },
    ]);
  });

  it("nennt den Weg, über den gewählt wurde: Karte, Liste oder Leiste", () => {
    meldeGebiet("kommune_an", "osnabrueck", "karte");
    meldeGebiet("region_rueckgaengig", "sh");
    expect(gemeldet).toEqual([
      { name: "gebiet_geaendert", detail: { aktion: "kommune_an", gebiet: "osnabrueck", weg: "karte" } },
      { name: "gebiet_geaendert", detail: { aktion: "region_rueckgaengig", gebiet: "sh" } },
    ]);
  });
});

describe("meldeGebietKarte", () => {
  it("meldet Zoom und Ansicht der Gebietskarte, die Ansicht als festes Wort", () => {
    meldeGebietKarte("zoom");
    meldeGebietKarte("ansicht", { ansicht: "liste" });
    expect(gemeldet).toEqual([
      { name: "gebiet_karte", detail: { aktion: "zoom" } },
      { name: "gebiet_karte", detail: { aktion: "ansicht", ansicht: "liste" } },
    ]);
  });
});

describe("meldeGebietSuche", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("meldet nach Ruhe einmal je Anlauf, mit Ergebnisart statt Begriff", () => {
    meldeGebietSuche("Qu", "eigen");
    meldeGebietSuche("Lindenstadt", "fremd");
    expect(gemeldet).toEqual([]);
    vi.advanceTimersByTime(SUCHE_RUHE_MS);
    expect(gemeldet).toEqual([{ name: "gebiet_karte", detail: { aktion: "suche", ergebnis: "fremd" } }]);
  });
});

describe("meldeThemenFilter", () => {
  it("unterscheidet Setzen und Zurücksetzen, ohne den Wert", () => {
    meldeThemenFilter("typ", true);
    meldeThemenFilter("kommune", false);
    expect(gemeldet).toEqual([
      { name: "themen_filter", detail: { filter: "typ", aktion: "setzen" } },
      { name: "themen_filter", detail: { filter: "kommune", aktion: "zuruecksetzen" } },
    ]);
  });
});

describe("meldeThemenSuche", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("meldet erst nach Ruhe im Suchfeld, einmal je Anlauf, ohne den Begriff", () => {
    meldeThemenSuche("Sch");
    meldeThemenSuche("Schule");
    expect(gemeldet).toEqual([]);
    vi.advanceTimersByTime(SUCHE_RUHE_MS);
    meldeThemenSuche("");
    vi.advanceTimersByTime(SUCHE_RUHE_MS);
    expect(gemeldet).toEqual([
      { name: "themen_filter", detail: { filter: "suche", aktion: "setzen" } },
      { name: "themen_filter", detail: { filter: "suche", aktion: "zuruecksetzen" } },
    ]);
  });
});

describe("meldePdfSuche", () => {
  it("meldet je Dokument und Aktion einmal, nicht jeden Tastendruck", () => {
    meldePdfSuche("springen", "a.pdf");
    meldePdfSuche("springen", "a.pdf");
    meldePdfSuche("seite", "a.pdf");
    meldePdfSuche("springen", "b.pdf");
    expect(gemeldet).toEqual([
      { name: "pdf_suche", detail: { aktion: "springen" } },
      { name: "pdf_suche", detail: { aktion: "seite" } },
      { name: "pdf_suche", detail: { aktion: "springen" } },
    ]);
  });
});

describe("Personendossier", () => {
  it("meldet Reiter und Fundstellen-Segment als feste Wörter", () => {
    meldeDossierReiter("funde", "taste");
    meldeFundstellenSegment("anwesenheit");
    expect(gemeldet).toEqual([
      { name: "dossier_reiter", detail: { reiter: "funde", weg: "taste" } },
      { name: "person_fundstellen_segment", detail: { segment: "anwesenheit" } },
    ]);
  });
});

describe("Heute und Kommunen-Wunsch", () => {
  it("meldet die Heute-Aktion mit festem Fokus-Wort", () => {
    meldeHeute("fokus", "themen");
    meldeHeute("alle_gelesen");
    meldeKommuneWunsch(true);
    meldeKommuneWunsch(false, "karte");
    expect(gemeldet).toEqual([
      { name: "heute_aktion", detail: { aktion: "fokus", fokus: "themen" } },
      { name: "heute_aktion", detail: { aktion: "alle_gelesen" } },
      { name: "kommune_gewuenscht", detail: { bescheid: true } },
      { name: "kommune_gewuenscht", detail: { bescheid: false, weg: "karte" } },
    ]);
  });
});

describe("Registry", () => {
  it("kennt jedes Ereignis dieser Datei mit seinen Detail-Schlüsseln", () => {
    meldeKontakt("anruf");
    meldeGebiet("region", "lindental");
    meldeThemenFilter("typ", true);
    meldePdfSuche("zuruecksetzen", "c.pdf");
    meldeFundstellenSegment("inhalt");
    meldeDossierReiter("meldungen", "klick");
    meldeHeute("fokus", "neu");
    meldeKommuneWunsch(false);
    for (const { name, detail } of gemeldet) {
      const eintrag = FEATURE_REGISTRY[name];
      expect(eintrag, name).toBeDefined();
      for (const schluessel of Object.keys(detail ?? {})) {
        expect(eintrag.detail, `${name}.${schluessel}`).toContain(schluessel);
      }
    }
  });
});
