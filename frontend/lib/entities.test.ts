import { describe, it, expect } from "vitest";
import {
  filterEntities,
  typFacetCounts,
  stadtFacetCounts,
  isValidEntityId,
  chipsForDoc,
  encodeThemenFilter,
  parseThemenFilter,
  DEFAULT_THEMEN_FILTER,
  pdfKeyFromUrl,
  sortEntityDocs,
  buildEntityChipsMap,
  applyHiddenStaedteToIndex,
  entityInDoc,
  chipListWithActive,
  stadtFilterAfterHidden,
  type EntityDocRef,
  type EntityIndexEntry,
  type ByDocEntity,
} from "./entities";

// Fixture-Helfer: frei erfundene Werte in der Form des NER-Registers.
function E(over: Partial<EntityIndexEntry> = {}): EntityIndexEntry {
  return {
    id: "e-3fa2b1c9d4e0",
    typ: "bauprojekt",
    name: "Feuerwache Süd",
    staedte: ["Ahornfeld"],
    n_docs: 4,
    person_id: null,
    letztes_datum: "2026-06-25",
    ...over,
  };
}

describe("filterEntities", () => {
  it("kombiniert Stadt-Filter und Suche (Stadt muss in staedte[] stehen)", () => {
    const index = [
      E({ id: "e-000000000001", name: "Feuerwache Süd", staedte: ["Ahornfeld"] }),
      E({ id: "e-000000000002", name: "Feuerwache Birkenhain", staedte: ["Birkenhain"] }),
      E({ id: "e-000000000003", name: "Stadthalle Ahornfeld", staedte: ["Ahornfeld"] }),
    ];
    const out = filterEntities(index, { q: "feuerwache", typen: [], stadt: "Ahornfeld" });
    expect(out.map((e) => e.name)).toEqual(["Feuerwache Süd"]);
  });

  it("filtert nach Typ und sortiert nach n_docs absteigend, dann Name aufsteigend", () => {
    const index = [
      E({ id: "e-000000000001", typ: "person", name: "Tobias Lindner", n_docs: 9 }),
      E({ id: "e-000000000002", typ: "bauprojekt", name: "Feuerwache Süd", n_docs: 4 }),
      E({ id: "e-000000000003", typ: "bauprojekt", name: "Stadthalle Ahornfeld", n_docs: 4 }),
      E({
        id: "e-000000000004",
        typ: "bauprojekt",
        name: "Sporthalle am Deich",
        n_docs: 7,
      }),
    ];
    const out = filterEntities(index, { q: "", typen: ["bauprojekt"], stadt: "" });
    expect(out.map((e) => e.name)).toEqual([
      "Sporthalle am Deich",
      "Feuerwache Süd",
      "Stadthalle Ahornfeld",
    ]);
  });
});

describe("Suche (diakritik-insensitiv)", () => {
  it("findet Umlaut-Namen mit umlautfreier Eingabe und umgekehrt", () => {
    const index = [
      E({ id: "e-000000000001", name: "Radweg am Mühlenbach" }),
      E({ id: "e-000000000002", name: "Bebauungsplan Nr. 7 Heidefeld" }),
    ];
    const hit = (q: string) =>
      filterEntities(index, { q, typen: [], stadt: "" }).map((e) => e.id);
    expect(hit("muhlen")).toEqual(["e-000000000001"]);
    expect(hit("Mühlen")).toEqual(["e-000000000001"]);
    expect(hit("heidefeld")).toEqual(["e-000000000002"]);
    expect(hit("xyz")).toEqual([]);
  });
});

describe("isValidEntityId", () => {
  it("akzeptiert nur das Format e-<12 hex> (Traversal-/SSRF-Schutz im Loader)", () => {
    expect(isValidEntityId("e-3fa2b1c9d4e0")).toBe(true);
    expect(isValidEntityId("e-000000000001")).toBe(true);
    // Falsche Länge, Großbuchstaben, fremde Präfixe, Pfad-Tricks -> alles raus.
    expect(isValidEntityId("e-3fa2b1c9d4e")).toBe(false);
    expect(isValidEntityId("e-3fa2b1c9d4e0a")).toBe(false);
    expect(isValidEntityId("e-3FA2B1C9D4E0")).toBe(false);
    expect(isValidEntityId("p-3fa2b1c9d4e0")).toBe(false);
    expect(isValidEntityId("../etc/passwd")).toBe(false);
    expect(isValidEntityId("e-3fa2b1c9d4e0/../x")).toBe(false);
    expect(isValidEntityId("")).toBe(false);
  });
});

describe("buildEntityChipsMap", () => {
  const BASE = "https://storage.googleapis.com/example-ratsmonitor-data";

  it("mappt Vorlagen-Ids über den pdf_key des Haupt-PDFs auf ihre Chips (leere Einträge fehlen)", () => {
    const vorlagen = [
      { id: "ahornfeld:DS-2025-0412", pdf_view_url: `${BASE}/ahornfeld/vorlagen/DS-2025-0412/00_vorlage.pdf` },
      { id: "melle:VO/2025/1", pdf_view_url: `${BASE}/melle/vorlagen/VO_2025_1/00_vorlage.pdf` },
      { id: "ohne-pdf", pdf_view_url: null },
    ];
    const bydoc = {
      "ahornfeld/vorlagen/DS-2025-0412/00_vorlage.pdf": [
        {
          id: "e-3fa2b1c9d4e0",
          typ: "bauprojekt" as const,
          name: "Feuerwache Süd",
          mentions: ["Neubau der Feuerwache Süd"],
          person_id: null,
        },
      ],
    };
    expect(buildEntityChipsMap(vorlagen, bydoc, BASE)).toEqual({
      "ahornfeld:DS-2025-0412": [
        { id: "e-3fa2b1c9d4e0", typ: "bauprojekt", name: "Feuerwache Süd" },
      ],
    });
  });
});

describe("sortEntityDocs", () => {
  it("sortiert chronologisch absteigend, Dokumente ohne Datum ans Ende; Eingabe bleibt unverändert", () => {
    const D = (datum: string | null) => ({ datum }) as EntityDocRef;
    const docs = [D(null), D("2025-11-20"), D("2026-06-25"), D("2026-01-05")];
    expect(sortEntityDocs(docs).map((d) => d.datum)).toEqual([
      "2026-06-25",
      "2026-01-05",
      "2025-11-20",
      null,
    ]);
    // Kein Mutieren der Eingabe (Muster personen.sortBehandelt).
    expect(docs[0].datum).toBe(null);
  });
});

describe("pdfKeyFromUrl", () => {
  const BASE = "https://storage.googleapis.com/example-ratsmonitor-data";

  it("leitet den unquoted GCS-Objekt-Key aus einer öffentlichen PDF-URL ab", () => {
    expect(pdfKeyFromUrl(`${BASE}/ahornfeld/vorlagen/DS-2025-0412/00_vorlage.pdf`, BASE)).toBe(
      "ahornfeld/vorlagen/DS-2025-0412/00_vorlage.pdf"
    );
    // Prozent-kodierte Keys werden dekodiert (bydoc keyt unquoted).
    expect(pdfKeyFromUrl(`${BASE}/melle/vorlagen/VO%202025/01_anlage.pdf`, BASE)).toBe(
      "melle/vorlagen/VO 2025/01_anlage.pdf"
    );
  });

  it("liefert null für fremde Hosts, leere Werte und kaputtes Encoding", () => {
    expect(pdfKeyFromUrl("https://boese.example/x.pdf", BASE)).toBe(null);
    expect(pdfKeyFromUrl(null, BASE)).toBe(null);
    expect(pdfKeyFromUrl(`${BASE}/kaputt%2.pdf`, BASE)).toBe(null);
  });
});

describe("Themen-URL-State", () => {
  it("Round-Trip: encode → parse liefert denselben Filterzustand", () => {
    const f = { q: "feuerwache", typen: ["bauprojekt", "bplan"], stadt: "Ahornfeld" };
    expect(parseThemenFilter(encodeThemenFilter(f))).toEqual(f);
  });

  it("Defaults werden weggelassen (leerer Filter → leerer Query-String)", () => {
    expect(encodeThemenFilter(DEFAULT_THEMEN_FILTER)).toBe("");
    expect(parseThemenFilter("")).toEqual(DEFAULT_THEMEN_FILTER);
  });

  it("ist robust gegen Müll: unbekannte Typen fliegen raus, ? wird toleriert", () => {
    expect(parseThemenFilter("?typ=bauprojekt,,quatsch&q=+x+")).toEqual({
      q: "x",
      typen: ["bauprojekt"],
      stadt: "",
    });
  });
});

describe("chipsForDoc", () => {
  // bydoc-Eintrag-Helfer (data/entities-bydoc.json, docs[<pdf_key>]).
  function B(id: string, typ: ByDocEntity["typ"], name: string): ByDocEntity {
    return { id, typ, name, mentions: [name], person_id: null };
  }

  it("priorisiert Vorhaben-Typen, kappt bei 3 und zeigt fraktion nie", () => {
    const entities = [
      B("e-000000000001", "fraktion", "CDU"),
      B("e-000000000002", "person", "Tobias Lindner"),
      B("e-000000000003", "organisation", "Stadtwerke Ahornfeld GmbH"),
      B("e-000000000004", "bauprojekt", "Feuerwache Süd"),
      B("e-000000000005", "bplan", "Bebauungsplan Nr. 7 Heidefeld"),
      B("e-000000000006", "projekt", "Sporthalle am Deich"),
      B("e-000000000007", "ort", "Ahornfeld"),
    ];
    // Vorhaben (bauprojekt/bplan/projekt) füllen die 3 Plätze vor
    // organisation/person/ort; fraktion taucht nie als Chip auf.
    expect(chipsForDoc(entities)).toEqual([
      { id: "e-000000000004", typ: "bauprojekt", name: "Feuerwache Süd" },
      { id: "e-000000000005", typ: "bplan", name: "Bebauungsplan Nr. 7 Heidefeld" },
      { id: "e-000000000006", typ: "projekt", name: "Sporthalle am Deich" },
    ]);
  });

  it("füllt freie Plätze mit organisation/person/ort auf (Reihenfolge bleibt stabil)", () => {
    const entities = [
      B("e-000000000001", "person", "Tobias Lindner"),
      B("e-000000000002", "bauprojekt", "Feuerwache Süd"),
      B("e-000000000003", "fraktion", "CDU"),
      B("e-000000000004", "ort", "Birkenhain"),
    ];
    expect(chipsForDoc(entities).map((c) => c.id)).toEqual([
      "e-000000000002", // Vorhaben zuerst
      "e-000000000001", // dann übrige in Eingabereihenfolge
      "e-000000000004",
    ]);
  });
});

describe("Facetten-Zählung", () => {
  const index = [
    E({ id: "e-000000000001", typ: "bauprojekt", name: "Feuerwache Süd", staedte: ["Ahornfeld"] }),
    E({ id: "e-000000000002", typ: "person", name: "Tobias Lindner", staedte: ["Ahornfeld"] }),
    E({ id: "e-000000000003", typ: "bauprojekt", name: "Rathaus Melle", staedte: ["Melle"] }),
  ];

  it("Typ-Zähler klammern den Typ-Filter aus, respektieren aber Stadt + Suche", () => {
    // Typ "person" ist gewählt — die bauprojekt-Option muss trotzdem ihre Zahl
    // im Rahmen des Stadt-Filters zeigen (sonst wäre sie nie zuwählbar).
    const counts = typFacetCounts(index, { q: "", typen: ["person"], stadt: "Ahornfeld" });
    expect(counts.get("bauprojekt")).toBe(1);
    expect(counts.get("person")).toBe(1);
    expect(counts.get("ort") ?? 0).toBe(0);
  });

  it("Stadt-Zähler klammern den Stadt-Filter aus, respektieren aber den Typ", () => {
    const counts = stadtFacetCounts(index, { q: "", typen: ["bauprojekt"], stadt: "Melle" });
    expect(counts.get("Ahornfeld")).toBe(1);
    expect(counts.get("Melle")).toBe(1);
  });
});

describe("chipListWithActive (aktive Werte bleiben abwählbar)", () => {
  it("hängt aktive Werte an, die in der abgeleiteten Liste fehlen (geteilter Link mit unbekannter Stadt)", () => {
    // Der Stadt-Filter "Atlantis" kommt aus einem geteilten Link, taucht aber
    // in keiner Entität auf — ohne eigenen Chip wirkte er unsichtbar weiter
    // (dauerhaft "0 Themen") und wäre nirgends abwählbar.
    expect(chipListWithActive(["Melle", "Ahornfeld"], ["Atlantis"])).toEqual([
      "Melle",
      "Ahornfeld",
      "Atlantis",
    ]);
  });

  it("doppelt vorhandene aktive Werte nicht und ignoriert leere (Typen-Facette)", () => {
    // ?typ=ort ist gültig, aber der Index trägt gerade keine ort-Entitäten ->
    // "ort" muss als Chip erscheinen; "bauprojekt" ist schon da, "" fliegt raus.
    expect(chipListWithActive(["bauprojekt", "person"], ["bauprojekt", "ort", ""])).toEqual([
      "bauprojekt",
      "person",
      "ort",
    ]);
  });
});

describe("stadtFilterAfterHidden (Gebiet vs. aktiver Stadt-Filter)", () => {
  it("setzt eine aktive Stadt zurück, die außerhalb des Gebiets liegt", () => {
    // Der Nutzer filtert auf Gemeinde Berge und wählt dann ein Gebiet ohne die
    // Samtgemeinde Fürstenau — ohne Cleanup filterte die unsichtbare Stadt
    // dauerhaft auf "0 Themen" (analog explorer-client).
    expect(stadtFilterAfterHidden("Gemeinde Berge", new Set(["Melle"]))).toBe("");
    expect(stadtFilterAfterHidden("Bersenbrück", new Set(["Melle"]))).toBe("");
  });

  it("lässt eine Stadt im Gebiet (und den leeren Filter) unverändert", () => {
    // Samtgemeinde-Abbildung: „Gemeinde Berge" gehört zur Samtgemeinde Fürstenau.
    expect(stadtFilterAfterHidden("Gemeinde Berge", new Set(["Samtgemeinde Fürstenau"]))).toBe(
      "Gemeinde Berge"
    );
    expect(stadtFilterAfterHidden("Melle", new Set(["Melle"]))).toBe("Melle");
    expect(stadtFilterAfterHidden("", new Set(["Melle"]))).toBe("");
  });

  it("lässt bei „nie gewählt\" alles stehen", () => {
    expect(stadtFilterAfterHidden("Gemeinde Berge", null)).toBe("Gemeinde Berge");
  });
});

describe("applyHiddenStaedteToIndex (persönliches Gebiet)", () => {
  it("blendet Entitäten außerhalb des Gebiets aus — inkl. Samtgemeinde-Mapping (Gemeinde Berge -> Samtgemeinde Fürstenau)", () => {
    const index = [
      E({ id: "e-000000000001", staedte: ["Gemeinde Berge"] }),
      E({ id: "e-000000000002", staedte: ["Musterstadt"] }),
    ];
    const out = applyHiddenStaedteToIndex(index, new Set(["Musterstadt"]));
    expect(out.map((e) => e.id)).toEqual(["e-000000000002"]);
  });

  it("behält Entitäten mit mindestens einer Stadt im Gebiet und entfernt die anderen aus staedte[]", () => {
    const index = [
      E({ id: "e-000000000001", staedte: ["Musterstadt", "Gemeinde Berge"] }),
    ];
    const out = applyHiddenStaedteToIndex(index, new Set(["Musterstadt"]));
    expect(out).toHaveLength(1);
    expect(out[0].staedte).toEqual(["Musterstadt"]);
  });

  it("mappt die Portal-Stadt Bersenbrück auf die Samtgemeinde Bersenbrück", () => {
    const index = [E({ id: "e-000000000001", staedte: ["Bersenbrück"] })];
    expect(
      applyHiddenStaedteToIndex(index, new Set(["Samtgemeinde Bersenbrück"]))
    ).toHaveLength(1);
    expect(applyHiddenStaedteToIndex(index, new Set(["Melle"]))).toEqual([]);
  });

  it("gibt bei „nie gewählt\" dieselbe Referenz zurück (stabile useMemo-Deps)", () => {
    const index = [E()];
    expect(applyHiddenStaedteToIndex(index, null)).toBe(index);
  });

  it("zeigt bei leerer Auswahl nichts", () => {
    expect(applyHiddenStaedteToIndex([E()], new Set())).toEqual([]);
  });
});

describe("entityInDoc (gehört die Entity-Id zu diesem Dokument?)", () => {
  const doc = (id: string): ByDocEntity => ({
    id,
    typ: "bauprojekt",
    name: "Feuerwache Süd",
    mentions: ["Feuerwache Süd"],
    person_id: null,
  });
  const docEntities = [doc("e-3fa2b1c9d4e0"), doc("e-aaaabbbbcccc")];

  it("erkennt eine Entity-Id des Dokuments", () => {
    expect(entityInDoc(docEntities, "e-aaaabbbbcccc")).toBe(true);
  });

  it("weist eine formal gültige, aber fremde Id ab (Deep-Link-Rateversuch)", () => {
    expect(entityInDoc(docEntities, "e-000000000000")).toBe(false);
    expect(entityInDoc([], "e-3fa2b1c9d4e0")).toBe(false);
    expect(entityInDoc(docEntities, undefined)).toBe(false);
  });
});


describe("Themen-Register im aktiven Gebiet", () => {
  it("lässt Entitäten eines anderen Gebiets ganz weg", () => {
    const index = [
      E({ id: "e-000000000001", staedte: ["Melle"] }),
      E({ id: "e-000000000002", staedte: ["Gemeinde Sylt"] }),
    ];
    expect(
      applyHiddenStaedteToIndex(index, null, "osnabrueck").map((e) => e.id)
    ).toEqual(["e-000000000001"]);
    expect(applyHiddenStaedteToIndex(index, null, "sh").map((e) => e.id)).toEqual([
      "e-000000000002",
    ]);
  });

  it("stutzt eine Entität, die über zwei Gebiete streut, auf das aktive", () => {
    const index = [E({ id: "e-000000000003", staedte: ["Melle", "Gemeinde Sylt"] })];
    expect(applyHiddenStaedteToIndex(index, null, "osnabrueck")[0].staedte).toEqual([
      "Melle",
    ]);
  });

  it("wirft einen Stadt-Filter aus einem fremden Gebiet weg", () => {
    expect(stadtFilterAfterHidden("Gemeinde Sylt", null, "osnabrueck")).toBe("");
    expect(stadtFilterAfterHidden("Melle", null, "osnabrueck")).toBe("Melle");
  });
});
