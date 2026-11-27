import { describe, it, expect } from "vitest";
import {
  isValidPersonId,
  personenListe,
  initials,
  partitionMitgliedschaften,
  groupByKommune,
  isMerged,
  searchPersonIndex,
  fraktionsZeile,
  fraktionsHinweisKommunen,
  sortBehandelt,
  type PersonMitgliedschaft,
  type PersonMerge,
  type PersonIndexEntry,
  type PersonBehandelteVorlage,
} from "./personen";

function M(over: Partial<PersonMitgliedschaft> = {}): PersonMitgliedschaft {
  return {
    slug: "melle", stadt: "Melle", gremium_id: "melle:g1", gremium_name: "Rat",
    gremium_art: "Rat", rolle: "Mitglied", fraktion: "CDU", von: null, bis: null,
    wahlperiode: null, stimmrecht: null, aktuell: true, ...over,
  };
}

function IX(over: Partial<PersonIndexEntry> = {}): PersonIndexEntry {
  return {
    canonical_id: "p-aaaaaa", name: "Anna Weber", fraktionen: ["CDU"],
    kommunen: ["Melle"], hat_foto: false, ...over,
  };
}

function B(over: Partial<PersonBehandelteVorlage> = {}): PersonBehandelteVorlage {
  return {
    vorlage_id: "v1", titel: "Vorlage", datum: "2025-01-01", slug: "melle",
    gremium_name: "Rat", rolle_im_gremium: "Mitglied", ...over,
  };
}

describe("isValidPersonId", () => {
  it("akzeptiert kanonische IDs, lehnt Traversal ab", () => {
    expect(isValidPersonId("p-514b4a80f10a")).toBe(true);
    expect(isValidPersonId("../etc/passwd")).toBe(false);
    expect(isValidPersonId("p-../x")).toBe(false);
    expect(isValidPersonId("melle:2")).toBe(false);
  });
});

describe("initials", () => {
  it("bildet Initialen aus Vor- und Nachname", () => {
    expect(initials("Anna Weber")).toBe("AW");
    expect(initials("Karl-Heinz Bauer")).toBe("KB");
    expect(initials("Solo")).toBe("SO");
    expect(initials("")).toBe("?");
  });
});

describe("partitionMitgliedschaften", () => {
  it("trennt aktuelle von frueheren", () => {
    const { aktuell, frueher } = partitionMitgliedschaften([
      M({ aktuell: true }),
      M({ aktuell: false, bis: "2020-01-01" }),
    ]);
    expect(aktuell).toHaveLength(1);
    expect(frueher).toHaveLength(1);
  });

  it("führt ein künftiges Mandat weder als aktuell noch als früher", () => {
    // Nach der Kommunalwahl: gewählt, Beginn 01.11.2026. „Frühere Gremien"
    // wäre eine falsche Tatsachenbehauptung.
    const { aktuell, frueher, kuenftig } = partitionMitgliedschaften([
      M({ aktuell: true }),
      M({ aktuell: false, kuenftig: true, von: "2026-11-01" }),
      M({ aktuell: false, bis: "2020-01-01" }),
    ]);
    expect([aktuell.length, kuenftig.length, frueher.length]).toEqual([1, 1, 1]);
    expect(kuenftig[0].von).toBe("2026-11-01");
  });
});

describe("groupByKommune", () => {
  it("gruppiert nach Stadt in Auftritts-Reihenfolge", () => {
    const groups = groupByKommune([
      M({ stadt: "Melle" }),
      M({ stadt: "Hasenfeld" }),
      M({ stadt: "Melle" }),
    ]);
    expect(groups.map((g) => g.stadt)).toEqual(["Melle", "Hasenfeld"]);
    expect(groups[0].items).toHaveLength(2);
  });
});

describe("isMerged", () => {
  it("ist nur bei mehr als einer Quelle true", () => {
    const base: PersonMerge = { confidence: null, basis: "Einzelquelle", merged_from: [], possible_matches: [] };
    expect(isMerged(base)).toBe(false);
    expect(isMerged({ ...base, merged_from: [{} as never, {} as never] })).toBe(true);
  });
});

describe("searchPersonIndex", () => {
  const jurgen = IX({ canonical_id: "p-j", name: "Jürgen Schmidt", fraktionen: ["CDU"], kommunen: ["Hasenfeld"] });
  const anna = IX({ canonical_id: "p-a", name: "Anna Weber", fraktionen: ["SPD"], kommunen: ["Melle"] });
  const index = [jurgen, anna];

  it("liefert bei leerer/whitespace query eine leere Liste (Seite zeigt erst bei Eingabe Treffer)", () => {
    expect(searchPersonIndex(index, "")).toEqual([]);
    expect(searchPersonIndex(index, "   ")).toEqual([]);
  });

  it("matcht Teilstrings im Namen, case-insensitive", () => {
    expect(searchPersonIndex(index, "web").map((e) => e.canonical_id)).toEqual(["p-a"]);
    expect(searchPersonIndex(index, "ANNA").map((e) => e.canonical_id)).toEqual(["p-a"]);
  });

  it("ist umlaut-/akzent-tolerant: Juergen und jurgen finden Jürgen", () => {
    expect(searchPersonIndex(index, "Juergen").map((e) => e.canonical_id)).toEqual(["p-j"]);
    expect(searchPersonIndex(index, "jurgen").map((e) => e.canonical_id)).toEqual(["p-j"]);
    expect(searchPersonIndex(index, "Jürgen").map((e) => e.canonical_id)).toEqual(["p-j"]);
  });

  it("matcht auch nach Fraktion und Kommune", () => {
    expect(searchPersonIndex(index, "spd").map((e) => e.canonical_id)).toEqual(["p-a"]);
    expect(searchPersonIndex(index, "melle").map((e) => e.canonical_id)).toEqual(["p-a"]);
  });

  it("bewahrt die Eingabe-Reihenfolge und liefert bei keinem Treffer []", () => {
    expect(searchPersonIndex(index, "xyz")).toEqual([]);
    expect(searchPersonIndex([anna, jurgen], "e").map((e) => e.canonical_id)).toEqual(["p-a", "p-j"]);
  });
});

describe("sortBehandelt", () => {
  it("sortiert nach Datum absteigend, null-Datum ans Ende, kappt auf limit", () => {
    const list = [
      B({ vorlage_id: "alt", datum: "2024-01-01" }),
      B({ vorlage_id: "neu", datum: "2025-06-01" }),
      B({ vorlage_id: "ohne", datum: null }),
      B({ vorlage_id: "mitte", datum: "2024-08-01" }),
    ];
    expect(sortBehandelt(list, 25).map((b) => b.vorlage_id)).toEqual(["neu", "mitte", "alt", "ohne"]);
  });

  it("kappt auf das Limit", () => {
    const list = [
      B({ vorlage_id: "a", datum: "2025-03-01" }),
      B({ vorlage_id: "b", datum: "2025-02-01" }),
      B({ vorlage_id: "c", datum: "2025-01-01" }),
    ];
    expect(sortBehandelt(list, 2).map((b) => b.vorlage_id)).toEqual(["a", "b"]);
  });

  it("mutiert die Eingabeliste nicht", () => {
    const list = [B({ vorlage_id: "a", datum: "2024-01-01" }), B({ vorlage_id: "b", datum: "2025-01-01" })];
    sortBehandelt(list, 25);
    expect(list.map((b) => b.vorlage_id)).toEqual(["a", "b"]);
  });
});

// --- Liste für den Mandatsträger-Bereich -----------------------------------
//
// searchPersonIndex liefert ohne Suchbegriff bewusst NICHTS — das passte zur
// alten Seite, die nur ein Suchfeld war. Der Bereich zeigt jetzt von sich aus
// eine Liste; ein leeres Suchfeld darf also nicht mehr „keine Treffer" heißen.
describe("personenListe", () => {
  const idx: PersonIndexEntry[] = [
    { canonical_id: "p-aaaaaa", name: "Zora Ahlers", fraktionen: ["SPD"], kommunen: ["Melle"], hat_foto: true },
    { canonical_id: "p-bbbbbb", name: "Anton Brinkmann", fraktionen: ["CDU"], kommunen: ["Belm"], hat_foto: false },
    { canonical_id: "p-cccccc", name: "Mia Class", fraktionen: ["Grüne"], kommunen: ["Melle"], hat_foto: true },
  ];

  it("zeigt ohne Suchbegriff alle Personen, nach Nachnamen sortiert", () => {
    // Nach NACHNAMEN, nicht nach Vornamen: In der Redaktion sucht man
    // „Brinkmann", nicht „Anton".
    expect(personenListe(idx, {}).map((p) => p.name)).toEqual([
      "Zora Ahlers",
      "Anton Brinkmann",
      "Mia Class",
    ]);
  });

  it("sucht weiter über Name, Fraktion und Kommune", () => {
    expect(personenListe(idx, { query: "CDU" }).map((p) => p.name)).toEqual(["Anton Brinkmann"]);
  });

  it("schränkt auf das persönliche Gebiet ein", () => {
    expect(personenListe(idx, { gebiet: new Set(["Belm"]) }).map((p) => p.name)).toEqual([
      "Anton Brinkmann",
    ]);
  });

  it("lässt bei „nie gewählt\" alle durch", () => {
    expect(personenListe(idx, { gebiet: null })).toHaveLength(3);
  });

  it("zeigt bei leerer Auswahl niemanden", () => {
    expect(personenListe(idx, { gebiet: new Set() })).toHaveLength(0);
  });

  it("erkennt eine Samtgemeinde hinter dem blossen Kommunennamen", () => {
    // Der Personen-Index führt „Gemeinde Berge", das Gebiet „Samtgemeinde
    // Fürstenau". Ohne die Namens-Abbildung fiele diese Person still heraus.
    const sg: PersonIndexEntry[] = [
      {
        canonical_id: "p-dddddd",
        name: "Nora Dreyer",
        fraktionen: [],
        kommunen: ["Gemeinde Berge"],
        hat_foto: false,
      },
    ];
    expect(
      personenListe(sg, { gebiet: new Set(["Samtgemeinde Fürstenau"]) })
    ).toHaveLength(1);
  });

  it("kann auf Profile mit Foto einschränken", () => {
    expect(personenListe(idx, { nurMitFoto: true }).map((p) => p.name)).toEqual([
      "Zora Ahlers",
      "Mia Class",
    ]);
  });
});

// Die Partei steht neben der Fraktion im Index ("fraktionslos" + Partei).
// Wer nach "Volt" sucht, soll den Einzelvertreter finden, obwohl keine
// Fraktion dieses Namens existiert.
describe("searchPersonIndex: Partei", () => {
  const sommerkamp = IX({
    canonical_id: "p-sommerkamp", name: "Lena Sommerkamp",
    fraktionen: ["fraktionslos"], parteien: ["Volt"], kommunen: ["Musterstadt"],
  });

  it("findet eine Person ueber ihre Partei", () => {
    expect(searchPersonIndex([sommerkamp], "Volt")).toEqual([sommerkamp]);
  });

  it("kommt ohne das Feld aus (aeltere Index-Staende)", () => {
    const ohne = IX({ canonical_id: "p-alt", name: "Anna Weber" });
    expect(searchPersonIndex([ohne], "Weber")).toEqual([ohne]);
  });
});

// In der Mandatstraeger-Liste steht nur eine kurze Zeile "Fraktion · Kommune".
// Ohne die Partei liest sich ein Einzelvertreter dort wie ein Parteiloser.
describe("fraktionsZeile", () => {
  it("haengt die Partei an, wenn die Fraktion sie nicht nennt", () => {
    expect(fraktionsZeile(["fraktionslos"], ["Volt"])).toBe("fraktionslos (Volt)");
  });

  it("nennt die Partei allein, wenn es keine Fraktion gibt", () => {
    expect(fraktionsZeile([], ["Volt"])).toBe("Volt");
  });

  it("wiederholt eine schon genannte Partei nicht", () => {
    expect(fraktionsZeile(["CDU-Fraktion"], [])).toBe("CDU-Fraktion");
  });

  it("bleibt leer, wenn beides fehlt", () => {
    expect(fraktionsZeile([], undefined)).toBe("");
  });
});

describe("fraktionsHinweisKommunen", () => {
  // Das Dossier laedt gremien.json nicht. Ohne eigenes Feld im Profil fehlt bei
  // den 27 Hilteranern der Fraktions-Chip kommentarlos, und ein Leser haelt die
  // Luecke fuer einen Fehler des Ratsmonitors.
  it("nennt die Kommune, deren RIS keine Fraktionen fuehrt", () => {
    expect(
      fraktionsHinweisKommunen({ kommunen_ohne_fraktionen: ["Hilter a.T.W."] })
    ).toEqual(["Hilter a.T.W."]);
  });

  it("ist fuer ein Profil ohne das Feld leer", () => {
    // Alter GCS-Stand: das Feld entsteht erst mit dem naechsten Wochenlauf.
    expect(fraktionsHinweisKommunen({})).toEqual([]);
  });

  it("nennt nur die betroffene Quelle eines zusammengefuehrten Profils", () => {
    // Wer in Hilter UND in Melle ein Mandat hat, traegt einen Fraktions-Chip
    // aus Melle. Der Hinweis darf dann nur Hilter nennen.
    expect(
      fraktionsHinweisKommunen({
        kommunen: ["Hilter a.T.W.", "Melle"],
        kommunen_ohne_fraktionen: ["Hilter a.T.W."],
      })
    ).toEqual(["Hilter a.T.W."]);
  });
});
