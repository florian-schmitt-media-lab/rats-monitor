import { describe, it, expect } from "vitest";
import {
  type FilterState,
  DEFAULT_FILTERS,
  encodeFilters,
  parseFilters,
  FILTER_PARAMS,
} from "./url-state";

const state = (over: Partial<FilterState> = {}): FilterState => ({
  ...DEFAULT_FILTERS,
  ...over,
});

describe("DEFAULT_FILTERS", () => {
  it("enthält die Sitzungsdokument-Facette als leere Liste (inaktiv)", () => {
    expect(DEFAULT_FILTERS.sdok).toEqual([]);
  });
});

describe("encodeFilters", () => {
  it("liefert für den Default-Zustand einen leeren Query-String", () => {
    expect(encodeFilters(DEFAULT_FILTERS)).toBe("");
  });

  it("kodiert die Volltextsuche als q", () => {
    expect(encodeFilters(state({ q: "Bebauungsplan" }))).toBe("q=Bebauungsplan");
  });

  it("trimmt die Volltextsuche und lässt reinen Whitespace weg", () => {
    expect(encodeFilters(state({ q: "   " }))).toBe("");
    expect(encodeFilters(state({ q: "  Rat  " }))).toBe("q=Rat");
  });

  it("kodiert Mehrfach-Auswahlen komma-getrennt (Stadt, Vorlagenart)", () => {
    const s = state({ staedte: ["Melle", "Musterstadt"], arten: ["Antrag"] });
    const params = new URLSearchParams(encodeFilters(s));
    expect(params.get("stadt")).toBe("Melle,Musterstadt");
    expect(params.get("art")).toBe("Antrag");
  });

  it("kodiert die Gemeinde-Auswahl (Samtgemeinde-Aufschlüsselung) komma-getrennt", () => {
    const s = state({ gemeinden: ["Gemeinde Rieste", "Eichendorf"] });
    expect(new URLSearchParams(encodeFilters(s)).get("gemeinde")).toBe(
      "Gemeinde Rieste,Eichendorf"
    );
  });

  it("kodiert die Sitzungsdokument-Auswahl komma-getrennt als sdok", () => {
    const s = state({ sdok: ["protokoll", "beschlussuebersicht"] });
    expect(new URLSearchParams(encodeFilters(s)).get("sdok")).toBe(
      "protokoll,beschlussuebersicht"
    );
  });

  it("lässt eine leere Sitzungsdokument-Auswahl in der URL weg", () => {
    expect(encodeFilters(state({ sdok: [] }))).toBe("");
  });

  it("lässt die Standard-Sortierung (date_desc) weg, kodiert abweichende", () => {
    expect(encodeFilters(state({ sort: "date_desc" }))).toBe("");
    expect(encodeFilters(state({ sort: "date_asc" }))).toBe("sort=date_asc");
  });

  it("kodiert den OCR-Filter nur wenn aktiv (Default aus = weggelassen)", () => {
    expect(encodeFilters(state({ ocr: false }))).toBe("");
    expect(encodeFilters(state({ ocr: true }))).toBe("ocr=1");
  });

  it("kodiert Dienststelle, Gremium und Zeitraum", () => {
    const s = state({
      dst: "Bauamt",
      gremiumId: "musterstadt:42",
      mfrom: "2026-01",
      mto: "2026-06",
    });
    const params = new URLSearchParams(encodeFilters(s));
    expect(params.get("dst")).toBe("Bauamt");
    expect(params.get("gremium")).toBe("musterstadt:42");
    expect(params.get("von")).toBe("2026-01");
    expect(params.get("bis")).toBe("2026-06");
  });
});

describe("parseFilters", () => {
  it("liefert für einen leeren String die Defaults", () => {
    expect(parseFilters("")).toEqual(DEFAULT_FILTERS);
    expect(parseFilters("?")).toEqual(DEFAULT_FILTERS);
  });

  it("parst Mehrfach-Auswahlen aus komma-getrennten Werten", () => {
    const r = parseFilters("?stadt=Melle,Musterstadt&art=Antrag");
    expect(r.staedte).toEqual(["Melle", "Musterstadt"]);
    expect(r.arten).toEqual(["Antrag"]);
  });

  it("parst die Gemeinde-Auswahl", () => {
    expect(parseFilters("?gemeinde=Gemeinde Rieste,Eichendorf").gemeinden).toEqual([
      "Gemeinde Rieste",
      "Eichendorf",
    ]);
  });

  it("ignoriert unbekannte Sortierwerte und fällt auf den Default zurück", () => {
    expect(parseFilters("?sort=quatsch").sort).toBe("date_desc");
    expect(parseFilters("?sort=vnr").sort).toBe("vnr");
  });

  it("führt mit oder ohne führendes Fragezeichen zum selben Ergebnis", () => {
    expect(parseFilters("q=Rat")).toEqual(parseFilters("?q=Rat"));
  });

  it("filtert leere Segmente aus Mehrfach-Auswahlen heraus", () => {
    expect(parseFilters("?stadt=,Melle,,").staedte).toEqual(["Melle"]);
  });

  it("ignoriert den früheren Volltext-Schalter (vt=1) rückstandslos (Alt-Links)", () => {
    // Die Volltextsuche ist jetzt der Default; ?vt=1 aus geteilten Alt-Links
    // darf keinen Effekt mehr haben und keinen unbekannten Zustand erzeugen.
    expect(parseFilters("?vt=1")).toEqual(DEFAULT_FILTERS);
  });

  it("parst die Sitzungsdokument-Auswahl und filtert leere Segmente heraus", () => {
    expect(parseFilters("?sdok=,protokoll,").sdok).toEqual(["protokoll"]);
    expect(parseFilters("?sdok=protokoll,einladung").sdok).toEqual([
      "protokoll",
      "einladung",
    ]);
  });

  it("parst den OCR-Schalter (ocr=1) und faellt sonst auf false zurueck", () => {
    expect(parseFilters("?ocr=1").ocr).toBe(true);
    expect(parseFilters("").ocr).toBe(false);
    expect(parseFilters("?ocr=0").ocr).toBe(false);
  });
});

describe("Round-Trip", () => {
  const cases: FilterState[] = [
    DEFAULT_FILTERS,
    state({ q: "Bebauungsplan Nr. 5" }),
    state({ staedte: ["Melle", "Musterstadt"], arten: ["Antrag", "Anfrage"] }),
    state({
      q: "Straße & Grün",
      dst: "Fachbereich Städtebau",
      gremiumId: "melle:7",
      mfrom: "2026-02",
      mto: "2026-05",
      sort: "vnr",
    }),
    state({ q: "klimaschutz" }),
    state({ sdok: ["protokoll", "einladung"] }),
    state({ staedte: ["Melle"], arten: ["Antrag"], sdok: ["tagesordnung"] }),
    state({ ocr: true }),
    state({ staedte: ["Melle"], ocr: true }),
    state({
      staedte: ["Samtgemeinde Bersenbrück"],
      gemeinden: ["Gemeinde Rieste", "Stadt Bersenbrück"],
    }),
  ];
  it.each(cases)("parse(encode(x)) === x", (s) => {
    expect(parseFilters(encodeFilters(s))).toEqual(s);
  });
});

describe("Beschluss-Status im Filterzustand", () => {
  it("überträgt Ergebnis und Abstimmung als eigene Parameter", () => {
    const q = encodeFilters({
      ...DEFAULT_FILTERS,
      status: ["angenommen", "abgelehnt"],
      mehrheit: ["einstimmig"],
    });
    expect(q).toContain("status=angenommen%2Cabgelehnt");
    expect(q).toContain("abst=einstimmig");
  });

  it("kommt als derselbe Zustand zurück", () => {
    const state = {
      ...DEFAULT_FILTERS,
      status: ["empfohlen"],
      mehrheit: ["mehrheitlich", "unklar"],
    };
    expect(parseFilters(encodeFilters(state))).toEqual(state);
  });

  it("lässt die leere Auswahl aus der URL weg", () => {
    expect(encodeFilters(DEFAULT_FILTERS)).not.toContain("status=");
    expect(encodeFilters(DEFAULT_FILTERS)).not.toContain("abst=");
  });

  it("zählt beide Parameter als Filter-Parameter (Alt-Link-Umleitung)", () => {
    expect(FILTER_PARAMS).toContain("status");
    expect(FILTER_PARAMS).toContain("abst");
  });
});
