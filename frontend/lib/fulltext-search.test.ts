import { describe, it, expect } from "vitest";
import {
  buildMatchQuery,
  splitSnippet,
  buildSearchSql,
  vorlageKey,
  bestHitsByVorlage,
  isSitzungHit,
  bestHitsBySitzung,
  applyLimit,
  moreState,
  type Hit,
} from "./fulltext-search";

// Minimaler Hit fuer applyLimit-Tests (nur die Anzahl zaehlt hier).
function fakeHits(n: number): Hit[] {
  return Array.from({ length: n }, (_, i) => ({
    id: i, doc_id: null, slug: "s", stadt: null, vorlagennummer: `VL-${i}`,
    rolle: null, label: null, detail_url: null, pdf_view_url: null,
    gremium: null, sitzungsdatum: null, sitzung_id: null, snip: "", rank: -1,
  }));
}

// ---------------------------------------------------------------------------
// buildMatchQuery — Roh-Eingabe -> sichere FTS5-MATCH-Expression.
// Sicherheits- und korrektheitskritisch: Nutzer-Text darf keine FTS5-Syntax
// (AND/OR/NEAR, Spalten-Filter, Klammern, Anführungszeichen) einschleusen; jeder
// Term wird gequotet und als Prefix (*) behandelt.
// ---------------------------------------------------------------------------
describe("buildMatchQuery", () => {
  // Fuer die Syntax-/Sicherheits-Tests bewusst KURZE Terme (< SPLIT_MIN_LEN):
  // sie bekommen keine Split-Varianten, die Expression bleibt minimal lesbar.
  // Die Schreibweisen-Expansion selbst ist separat getestet. Erwartungen sind
  // bit-genau identisch mit test_search_query.py (Server-Port).
  it("quotet einen einzelnen Term und haengt Prefix-* an", () => {
    expect(buildMatchQuery("rat")).toBe('"rat"*');
  });

  it("expandiert Komposita ab 5 Zeichen in Split-Phrasen-Varianten", () => {
    // Jede Zweiteilung als Phrase (letzter Teil >= 2 Zeichen), damit "ebike"
    // auch "E-Bike"/"E Bike" findet.
    expect(buildMatchQuery("ebike")).toBe(
      '("ebike"* OR "e bike"* OR "eb ike"* OR "ebi ke"*)'
    );
  });

  it("expandiert Bindestrich-Terme zu Phrase + Kompositum", () => {
    expect(buildMatchQuery("ost-viertel")).toBe('("ost viertel"* OR "ostviertel"*)');
  });

  it("verbindet mehrere Terme mit explizitem AND plus Kompositum-Alternative", () => {
    // Explizites AND (semantisch identisch zum frueheren impliziten AND) — noetig,
    // weil FTS5 implizites AND neben geklammerten OR-Gruppen als Syntaxfehler
    // ablehnt. Zweite OR-Alternative: benachbarte Terme als Kompositum ("Rathaus").
    expect(buildMatchQuery("rat haus")).toBe('("rat"* AND "haus"*) OR "rathaus"*');
  });

  it("liefert fuer leere / reine Whitespace-Eingabe einen leeren String", () => {
    expect(buildMatchQuery("")).toBe("");
    expect(buildMatchQuery("   ")).toBe("");
    expect(buildMatchQuery("\t\n")).toBe("");
  });

  it("kollabiert mehrfachen Whitespace zwischen Termen", () => {
    expect(buildMatchQuery("  rat   haus  ")).toBe('("rat"* AND "haus"*) OR "rathaus"*');
  });

  it("escaped eingebettete Anfuehrungszeichen (FTS5: \" verdoppeln)", () => {
    // Ein Term mit " darin darf die Quotierung nicht ausbrechen.
    expect(buildMatchQuery('ra"t')).toBe('"ra""t"*');
  });

  it("neutralisiert FTS5-Operatoren, indem sie als Literale gequotet werden", () => {
    // Das eingegebene "AND" bleibt gequotetes Literal; die generierten
    // AND/OR-Operatoren und Kompositum-Alternativen stammen allein von uns.
    expect(buildMatchQuery("rat AND bau")).toBe(
      '("rat"* AND "AND"* AND "bau"*)' +
        ' OR ("ratAND"* AND "bau"*)' +
        ' OR ("rat"* AND "ANDbau"*)'
    );
  });

  it("entfernt reine Syntax-/Sonderzeichen-Terme, die zu leeren Quotes wuerden", () => {
    // Zeichen wie ( ) : * ^ - alleinstehend ergeben keinen sinnvollen Term.
    expect(buildMatchQuery("(rat)")).toBe('"rat"*');
    expect(buildMatchQuery("* : ^")).toBe("");
    expect(buildMatchQuery("- rat")).toBe('"rat"*');
  });

  it("behandelt einen kompletten Anfuehrungszeichen-String sicher", () => {
    expect(buildMatchQuery('"')).toBe("");
    expect(buildMatchQuery('""')).toBe("");
  });

  it("erhaelt Umlaute und Ziffern im Term", () => {
    expect(buildMatchQuery("Grün 2026")).toBe('("Grün"* AND "2026"*) OR "Grün2026"*');
  });
});

// ---------------------------------------------------------------------------
// splitSnippet — char(1)/char(2)-Sentinel-Snippet -> Segmente (Treffer markiert).
// Ungerade Indizes sind die Treffer. Kein HTML — die sichere Trennung (statt
// dangerouslySetInnerHTML) verhindert Stored-XSS aus dem gescrapten PDF-Text.
// ---------------------------------------------------------------------------
describe("splitSnippet", () => {
  it("trennt Text ohne Treffer in ein einziges Nicht-Treffer-Segment", () => {
    expect(splitSnippet("nur text")).toEqual([{ text: "nur text", mark: false }]);
  });

  it("markiert einen von Sentinels umschlossenen Treffer", () => {
    // U+0001 = char(1) (Start), U+0002 = char(2) (Ende).
    const snip = "vor klima nach";
    expect(splitSnippet(snip)).toEqual([
      { text: "vor ", mark: false },
      { text: "klima", mark: true },
      { text: " nach", mark: false },
    ]);
  });

  it("verarbeitet mehrere Treffer", () => {
    const snip = "a x b";
    expect(splitSnippet(snip)).toEqual([
      { text: "", mark: false },
      { text: "a", mark: true },
      { text: " x ", mark: false },
      { text: "b", mark: true },
      { text: "", mark: false },
    ]);
  });

  it("liefert fuer leeren Snippet ein leeres Segment", () => {
    expect(splitSnippet("")).toEqual([{ text: "", mark: false }]);
  });
});

// ---------------------------------------------------------------------------
// buildSearchSql — die MATCH-Query. Gewichtet betreff ueber body (bm25 5:1),
// liefert Snippet + rank, sortiert nach bm25, LIMIT. Tolerant gegenueber dem
// schmaleren Proto-Schema (kein doc_id/rolle/label).
// ---------------------------------------------------------------------------
describe("buildSearchSql", () => {
  it("enthaelt die Kern-Klauseln (MATCH, bm25-Gewichtung, snippet, ORDER, LIMIT)", () => {
    const sql = buildSearchSql();
    expect(sql).toMatch(/docs_fts\s+MATCH\s+\?/);
    expect(sql).toMatch(/bm25\(docs_fts,\s*5(\.0)?,\s*1(\.0)?\)/);
    expect(sql).toMatch(/snippet\(docs_fts,\s*1,\s*char\(1\),\s*char\(2\)/);
    expect(sql).toMatch(/ORDER BY\s+bm25\(docs_fts,\s*5(\.0)?,\s*1(\.0)?\)/);
    expect(sql).toMatch(/LIMIT\s+50/);
  });

  it("selektiert im Voll-Schema doc_id/rolle/label", () => {
    const sql = buildSearchSql({ hasDocId: true, hasRolle: true, hasLabel: true });
    expect(sql).toMatch(/\bdoc_id\b/);
    expect(sql).toMatch(/\brolle\b/);
    expect(sql).toMatch(/\blabel\b/);
  });

  it("laesst fehlende Spalten weg (Proto-Schema), aber liefert sie als NULL-Alias", () => {
    const sql = buildSearchSql({ hasDocId: false, hasRolle: false, hasLabel: false });
    // Keine nackte Referenz auf die fehlende Spalte in der Selektion …
    expect(sql).not.toMatch(/d\.doc_id/);
    expect(sql).not.toMatch(/d\.rolle/);
    expect(sql).not.toMatch(/d\.label/);
    // … aber die Ergebnis-Aliasse existieren trotzdem (als NULL), damit der
    // Consumer ein stabiles Row-Shape bekommt.
    expect(sql).toMatch(/AS doc_id/);
    expect(sql).toMatch(/AS rolle/);
    expect(sql).toMatch(/AS label/);
  });

  it("selektiert im Voll-Schema die Sitzungs-Spalten (gremium/sitzungsdatum/sitzung_id)", () => {
    const sql = buildSearchSql({ hasSession: true });
    expect(sql).toMatch(/d\.gremium AS gremium/);
    expect(sql).toMatch(/d\.sitzungsdatum AS sitzungsdatum/);
    expect(sql).toMatch(/d\.sitzung_id AS sitzung_id/);
  });

  it("NULL-aliased die Sitzungs-Spalten im Alt-Schema", () => {
    const sql = buildSearchSql({ hasSession: false });
    expect(sql).not.toMatch(/d\.gremium/);
    expect(sql).not.toMatch(/d\.sitzung_id/);
    expect(sql).toMatch(/NULL AS gremium/);
    expect(sql).toMatch(/NULL AS sitzung_id/);
  });
});

// ---------------------------------------------------------------------------
// isSitzungHit / bestHitsBySitzung — Protokoll-/Sitzungs-Treffer erkennen und
// pro Sitzung (nicht pro Vorlage) auf den besten Treffer reduzieren. Sitzungs-
// Dokumente haben KEINE Vorlage-Eltern (vorlagennummer null) -> eigener Pfad.
// ---------------------------------------------------------------------------
describe("isSitzungHit", () => {
  const base: Hit = {
    id: 1, doc_id: null, slug: "melle", stadt: "Melle", vorlagennummer: null,
    rolle: null, label: null, detail_url: null, pdf_view_url: null,
    gremium: null, sitzungsdatum: null, sitzung_id: null, snip: "s", rank: -1,
  };
  it("erkennt einen Sitzungs-Treffer an gesetztem sitzung_id", () => {
    expect(isSitzungHit({ ...base, sitzung_id: "melle:4711" })).toBe(true);
  });
  it("ein Vorlagen-Treffer (kein sitzung_id) ist kein Sitzungs-Treffer", () => {
    expect(isSitzungHit({ ...base, vorlagennummer: "VL-1" })).toBe(false);
  });
});

describe("bestHitsBySitzung", () => {
  const hit = (over: Partial<Hit>): Hit => ({
    id: 1, doc_id: null, slug: "melle", stadt: "Melle", vorlagennummer: null,
    rolle: "protokoll", label: "Niederschrift", detail_url: null, pdf_view_url: null,
    gremium: "Rat", sitzungsdatum: "2026-03-12", sitzung_id: "melle:4711",
    snip: "s", rank: -1, ...over,
  });

  it("gruppiert je Sitzung und behaelt den besten (kleinsten) rank", () => {
    const map = bestHitsBySitzung([
      hit({ sitzung_id: "melle:1", rank: -1.0, snip: "schwach" }),
      hit({ sitzung_id: "melle:1", rank: -3.0, snip: "stark" }),
      hit({ sitzung_id: "melle:2", rank: -2.0, snip: "andere" }),
    ]);
    expect(map.get("melle:1")?.snip).toBe("stark");
    expect(map.get("melle:2")?.snip).toBe("andere");
    expect(map.size).toBe(2);
  });

  it("ignoriert Vorlagen-Treffer (ohne sitzung_id)", () => {
    const map = bestHitsBySitzung([
      hit({ sitzung_id: "melle:1" }),
      { ...hit({}), sitzung_id: null, vorlagennummer: "VL-1" },
    ]);
    expect(map.size).toBe(1);
    expect(map.has("melle:1")).toBe(true);
  });
});

// ---------------------------------------------------------------------------
// vorlageKey / bestHitsByVorlage — Dokument-Treffer auf die Eltern-Vorlage mappen.
// FTS matcht auf Dokument-Ebene (inkl. Anlagen); die UI listet VORLAGEN. Der
// stabile Join-Schluessel (in Proto- wie Voll-Schema vorhanden) ist slug +
// vorlagennummer. Mehrere Treffer je Vorlage -> bester (kleinster bm25-rank).
// ---------------------------------------------------------------------------
describe("vorlageKey", () => {
  it("baut einen normalisierten slug|vnr-Schluessel", () => {
    expect(vorlageKey("musterstadt", "VO/2026/0815")).toBe("musterstadt|vo/2026/0815");
  });

  it("trimmt und lowercased, toleriert null/leer", () => {
    expect(vorlageKey("  Melle ", " VL-1 ")).toBe("melle|vl-1");
    expect(vorlageKey(null, "x")).toBe("|x");
    expect(vorlageKey("melle", null)).toBe("melle|");
  });
});

describe("bestHitsByVorlage", () => {
  const hit = (over: Partial<Hit>): Hit => ({
    id: 1,
    doc_id: null,
    slug: "melle",
    stadt: "Melle",
    vorlagennummer: "VL-1",
    rolle: null,
    label: null,
    detail_url: null,
    pdf_view_url: null,
    gremium: null,
    sitzungsdatum: null,
    sitzung_id: null,
    snip: "s",
    rank: -1,
    ...over,
  });

  it("behaelt je Vorlage den Treffer mit dem kleinsten (besten) bm25-rank", () => {
    const map = bestHitsByVorlage([
      hit({ slug: "melle", vorlagennummer: "VL-1", rank: -1.0, snip: "schwach" }),
      hit({ slug: "melle", vorlagennummer: "VL-1", rank: -3.0, snip: "stark" }),
      hit({ slug: "os", vorlagennummer: "VO-9", rank: -2.0, snip: "andere" }),
    ]);
    expect(map.get("melle|vl-1")?.snip).toBe("stark");
    expect(map.get("os|vo-9")?.snip).toBe("andere");
    expect(map.size).toBe(2);
  });

  it("liefert fuer leere Trefferliste eine leere Map", () => {
    expect(bestHitsByVorlage([]).size).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// applyLimit — Lookahead-Trunkierung: das Frontend fragt limit+1 Treffer an und
// erkennt an "mehr als limit zurueck" (truncated), dass "Mehr laden" sinnvoll ist.
// Der ueberzaehlige (limit+1.) Treffer wird abgeschnitten und NIE angezeigt.
// ---------------------------------------------------------------------------
describe("applyLimit", () => {
  it("truncated=false, wenn weniger Treffer als das Limit", () => {
    const r = applyLimit(fakeHits(3), 50);
    expect(r.truncated).toBe(false);
    expect(r.hits).toHaveLength(3);
  });

  it("truncated=false bei genau Limit-vielen Treffern (kein Lookahead-Ueberhang)", () => {
    const r = applyLimit(fakeHits(50), 50);
    expect(r.truncated).toBe(false);
    expect(r.hits).toHaveLength(50);
  });

  it("truncated=true und schneidet auf das Limit, wenn mehr zurueckkommt (limit+1)", () => {
    const r = applyLimit(fakeHits(51), 50);
    expect(r.truncated).toBe(true);
    expect(r.hits).toHaveLength(50);
  });

  it("leere Trefferliste -> nichts abgeschnitten, nicht truncated", () => {
    const r = applyLimit([], 50);
    expect(r.truncated).toBe(false);
    expect(r.hits).toHaveLength(0);
  });
});

// buildSearchSql: das gespiegelte limit (bit-genau zu search_query.build_search_sql).
describe("buildSearchSql limit", () => {
  it("default ist LIMIT 50", () => {
    expect(buildSearchSql()).toMatch(/LIMIT\s+50/);
  });

  it("uebernimmt ein custom limit", () => {
    const sql = buildSearchSql({}, 25);
    expect(sql).toMatch(/LIMIT\s+25/);
    expect(sql).not.toMatch(/LIMIT\s+50/);
  });
});

// ---------------------------------------------------------------------------
// moreState — welcher Trunkierungs-Zustand wird angezeigt? Trennt "lade mehr"
// (unter der Anzeige-Obergrenze) vom Ceiling ("Suche verfeinern"), damit der
// "Mehr laden"-Button am Server-Cap nicht lautlos verschwindet, sondern durch
// einen ehrlichen Hinweis ersetzt wird.
// ---------------------------------------------------------------------------
describe("moreState", () => {
  it("none, wenn nicht truncated", () => {
    expect(moreState(false, 50, 450)).toBe("none");
    expect(moreState(false, 450, 450)).toBe("none");
  });
  it("loadmore, wenn truncated und unter der Obergrenze", () => {
    expect(moreState(true, 50, 450)).toBe("loadmore");
    expect(moreState(true, 400, 450)).toBe("loadmore");
  });
  it("refine, wenn truncated und Obergrenze erreicht", () => {
    expect(moreState(true, 450, 450)).toBe("refine");
    expect(moreState(true, 500, 450)).toBe("refine");
  });
});
