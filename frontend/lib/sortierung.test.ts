import { describe, it, expect } from "vitest";
import {
  SORT_OPTIONEN,
  SORT_VALUES,
  SORT_DEFAULT,
  istSortValue,
  sortLabel,
} from "./sortierung";

describe("Sortier-Registry", () => {
  it("führt zu jedem Sortierwert genau eine Option", () => {
    expect(SORT_OPTIONEN.map((o) => o.value)).toEqual([...SORT_VALUES]);
  });

  it("kennt den Default date_desc", () => {
    expect(SORT_DEFAULT).toBe("date_desc");
  });

  it("erkennt gültige und ungültige Werte", () => {
    expect(istSortValue("vnr")).toBe(true);
    expect(istSortValue("relevanz")).toBe(true);
    expect(istSortValue("quatsch")).toBe(false);
    expect(istSortValue(null)).toBe(false);
  });

  it("liefert die Langfassung der Labels für die Debug-Mail", () => {
    // Zeichengleich zum bisherigen SORT_LABELS in feedback-context.ts, damit
    // die Mail nach dem Umzug der Registry unverändert liest.
    expect(sortLabel("date_desc")).toBe("Datum (neueste zuerst)");
    expect(sortLabel("date_asc")).toBe("Datum (älteste zuerst)");
    expect(sortLabel("vnr")).toBe("Vorlagennummer");
    expect(sortLabel("dst")).toBe("Dienststelle");
    expect(sortLabel("relevanz")).toBe("Relevanz");
  });

  it("markiert Relevanz als nur bei aktiver Suche sinnvoll", () => {
    const relevanz = SORT_OPTIONEN.find((o) => o.value === "relevanz");
    expect(relevanz?.nurBeiSuche).toBe(true);
    expect(SORT_OPTIONEN.filter((o) => o.nurBeiSuche)).toHaveLength(1);
  });

  it("markiert die Vorlagen-eigenen Sortierungen", () => {
    // vnr/dst haben an einem Sitzungsdokument keine Entsprechung.
    expect(SORT_OPTIONEN.filter((o) => o.nurVorlagen).map((o) => o.value)).toEqual([
      "vnr",
      "dst",
    ]);
  });
});

// ---------------------------------------------------------------------------
import { hatSchluessel, vergleicher, type Sortierbar } from "./sortierung";

function eintrag(teil: Partial<Sortierbar> & { id: string }): Sortierbar {
  return {
    datum: null,
    vorlagennummer: null,
    dienststelle: null,
    rang: null,
    vorrang: 0,
    ...teil,
  };
}

// Sortiert eine Liste und gibt nur die Ids zurück — die Erwartung im Test ist
// damit eine unabhängig hingeschriebene Reihenfolge, keine Nachrechnung.
function ids(liste: Sortierbar[], sort: Parameters<typeof vergleicher>[0]): string[] {
  return [...liste].sort(vergleicher(sort)).map((e) => e.id);
}

describe("vergleicher", () => {
  const a = eintrag({ id: "a", datum: "2026-01-10" });
  const b = eintrag({ id: "b", datum: "2026-03-01" });
  const c = eintrag({ id: "c", datum: "2025-12-24" });

  it("sortiert date_desc neueste zuerst", () => {
    expect(ids([a, b, c], "date_desc")).toEqual(["b", "a", "c"]);
  });

  it("sortiert date_asc älteste zuerst", () => {
    expect(ids([a, b, c], "date_asc")).toEqual(["c", "a", "b"]);
  });

  it("stellt Einträge ohne Datum in BEIDE Richtungen ans Ende", () => {
    // Bisher rutschten sie bei date_asc still nach vorn (leerer String sortiert
    // vor jedem Datum) und sahen dort wie die ältesten Treffer aus.
    const ohne = eintrag({ id: "ohne" });
    expect(ids([a, ohne, b], "date_desc")).toEqual(["b", "a", "ohne"]);
    expect(ids([a, ohne, b], "date_asc")).toEqual(["a", "b", "ohne"]);
  });

  it("sortiert nach Vorlagennummer, Einträge ohne Nummer ans Ende", () => {
    // Rein lexikografisch, ohne numerische Kollation — deshalb steht „VL-12"
    // vor „VL-3". Das ist bewusst das unveränderte Verhalten des Explorers
    // (bisher `(a.vorlagennummer||"").localeCompare(...)`); die Kollation
    // umzustellen wäre eine eigene Entscheidung, nicht Teil der Gruppierung.
    const v1 = eintrag({ id: "v1", vorlagennummer: "VL-12/2026", datum: "2026-01-01" });
    const v2 = eintrag({ id: "v2", vorlagennummer: "VL-3/2026", datum: "2026-01-01" });
    const ohne = eintrag({ id: "ohne", datum: "2026-05-05" });
    expect(ids([ohne, v1, v2], "vnr")).toEqual(["v1", "v2", "ohne"]);
  });

  it("sortiert nach Dienststelle", () => {
    const x = eintrag({ id: "x", dienststelle: "Bauamt" });
    const y = eintrag({ id: "y", dienststelle: "Amt für Ordnung" });
    expect(ids([x, y], "dst")).toEqual(["y", "x"]);
  });

  it("sortiert nach Relevanz: kleinerer bm25-Rang zuerst, ohne Rang ans Ende", () => {
    const gut = eintrag({ id: "gut", rang: -8.4 });
    const mittel = eintrag({ id: "mittel", rang: -2.1 });
    const ohne = eintrag({ id: "ohne", datum: "2026-09-09" });
    expect(ids([mittel, ohne, gut], "relevanz")).toEqual(["gut", "mittel", "ohne"]);
  });

  it("stellt den Vorrang über jede gewählte Sortierung", () => {
    // vorrang 0 = Metadaten-Treffer (Titel/Nummer), 1 = nur Volltext. Ein alter
    // Metadaten-Treffer steht weiter vor einem frischen Volltext-Treffer.
    const meta = eintrag({ id: "meta", datum: "2020-01-01", vorrang: 0 });
    const volltext = eintrag({ id: "volltext", datum: "2026-09-01", vorrang: 1 });
    expect(ids([volltext, meta], "date_desc")).toEqual(["meta", "volltext"]);
  });

  it("fällt bei Gleichstand auf Datum, dann Rang, dann Id zurück", () => {
    const gleich1 = eintrag({ id: "zz", dienststelle: "Bauamt", datum: "2026-01-01" });
    const gleich2 = eintrag({ id: "aa", dienststelle: "Bauamt", datum: "2026-01-01" });
    const neuer = eintrag({ id: "mm", dienststelle: "Bauamt", datum: "2026-06-01" });
    expect(ids([gleich1, neuer, gleich2], "dst")).toEqual(["mm", "aa", "zz"]);
  });

  it("ist deterministisch, egal in welcher Reihenfolge die Liste ankommt", () => {
    const liste = [a, b, c, eintrag({ id: "d" })];
    const vorwaerts = ids(liste, "date_desc");
    const rueckwaerts = ids([...liste].reverse(), "date_desc");
    expect(rueckwaerts).toEqual(vorwaerts);
  });
});

describe("hatSchluessel", () => {
  it("meldet, ob die gewählte Sortierung an diesem Eintrag greift", () => {
    const sitzungsdok = eintrag({ id: "s", datum: "2026-02-02" });
    expect(hatSchluessel(sitzungsdok, "date_desc")).toBe(true);
    expect(hatSchluessel(sitzungsdok, "vnr")).toBe(false);
    expect(hatSchluessel(sitzungsdok, "dst")).toBe(false);
    expect(hatSchluessel(sitzungsdok, "relevanz")).toBe(false);
    expect(hatSchluessel(eintrag({ id: "r", rang: -1 }), "relevanz")).toBe(true);
    expect(hatSchluessel(eintrag({ id: "o" }), "date_asc")).toBe(false);
  });
});
