import { describe, it, expect } from "vitest";
import { findHighlights, findEntityHighlights, highlightRect } from "./pdf-highlight";

describe("findHighlights", () => {
  it("finds a single term within one text item", () => {
    const items = [{ str: "Sachstand Begruenung Kirchhof" }];
    expect(findHighlights(items, ["Kirchhof"])).toEqual([
      { itemIndex: 0, start: 21, end: 29 },
    ]);
  });

  it("returns no highlights when the term is absent", () => {
    const items = [{ str: "Sachstand Begruenung Kirchhof" }];
    expect(findHighlights(items, ["Rathausmarkt"])).toEqual([]);
  });

  it("matches case-insensitively", () => {
    const items = [{ str: "Kirchhof" }];
    expect(findHighlights(items, ["kirchhof"])).toEqual([
      { itemIndex: 0, start: 0, end: 8 },
    ]);
  });

  it("finds every occurrence of a term", () => {
    const items = [{ str: "Rat und Rat" }];
    expect(findHighlights(items, ["Rat"])).toEqual([
      { itemIndex: 0, start: 0, end: 3 },
      { itemIndex: 0, start: 8, end: 11 },
    ]);
  });

  it("splits a match that spans two adjacent items", () => {
    // pdf.js hat "Kirchhof" auf zwei Items aufgeteilt ("Kirch" + "hof").
    const items = [{ str: "Kirch" }, { str: "hof" }];
    expect(findHighlights(items, ["Kirchhof"])).toEqual([
      { itemIndex: 0, start: 0, end: 5 },
      { itemIndex: 1, start: 0, end: 3 },
    ]);
  });

  it("highlights multiple terms at once", () => {
    const items = [{ str: "Begruenung am Kirchhof" }];
    expect(findHighlights(items, ["Begruenung", "Kirchhof"])).toEqual([
      { itemIndex: 0, start: 0, end: 10 },
      { itemIndex: 0, start: 14, end: 22 },
    ]);
  });

  it("ignores empty or whitespace-only terms", () => {
    const items = [{ str: "Kirchhof" }];
    expect(findHighlights(items, ["", "   "])).toEqual([]);
  });

  // Diakritik-unabhaengig wie der FTS-Index (unicode61 remove_diacritics 2):
  // der Suchbegriff "schwimmbad" muss "Schwimmbaedern" (im PDF mit echtem ae)
  // treffen, sonst scrollt der Viewer bei diesem Treffer nicht zur Fundstelle.
  // (Genau der reproduzierte Bug, in einer Vorlage zu Schwimmbädern.)
  it("matches diacritic-insensitively (umlauts fold like the FTS index)", () => {
    const items = [{ str: "von Schwimmbädern" }];
    // "Schwimmbaedern" beginnt bei Index 4; "schwimmbad" (10 Zeichen) deckt
    // "Schwimmbaed" ab (ae = ein Zeichen), also [4, 14).
    expect(findHighlights(items, ["schwimmbad"])).toEqual([
      { itemIndex: 0, start: 4, end: 14 },
    ]);
  });

  it("folds the query term's diacritics too", () => {
    const items = [{ str: "Über den Kirchhof" }];
    expect(findHighlights(items, ["über"])).toEqual([
      { itemIndex: 0, start: 0, end: 4 },
    ]);
  });

  // pdf.js fuegt an Zeilenumbruechen (hasEOL) KEIN trennendes Space ein: aus
  // "Neubau einer" + "Feuerwache Kirchfeld" wird "…einerFeuerwache…". Ein
  // Mehrwort-Begriff, der im PDF umbricht, muss trotzdem matchen — sonst
  // faellt das Highlight (und der &q=-Scroll) fuer JEDE umbrechende Phrase aus.
  it("matcht einen Mehrwort-Begriff über eine Item-Grenze ohne Trenn-Space (hasEOL)", () => {
    const items = [{ str: "Neubau einer" }, { str: "Feuerwache Kirchfeld" }];
    expect(findHighlights(items, ["einer Feuerwache"])).toEqual([
      { itemIndex: 0, start: 7, end: 12 },
      { itemIndex: 1, start: 0, end: 10 },
    ]);
  });

  // Manche Textlayer enthalten doppelte Spaces (Layout-Luecken) — der Begriff
  // kommt aber mit EINEM Space (Mention/&q=). Whitespace-Laeufe muessen fuers
  // Matching auf ein Space kollabieren, die Rechtecke aber auf den originalen
  // Zeichen sitzen (hier: beide Spaces liegen im Treffer-Bereich).
  it("matcht trotz Doppel-Space im Textlayer (Whitespace-Lauf kollabiert)", () => {
    const items = [{ str: "Neubau  einer Feuerwache" }];
    expect(findHighlights(items, ["Neubau einer"])).toEqual([
      { itemIndex: 0, start: 0, end: 13 },
    ]);
  });

  // Auch der Suchbegriff (mentions/&q= aus der URL) kann Whitespace-Muell
  // tragen (Doppel-Space, Zeilenumbruch) — er wird wie der Heuhaufen
  // normalisiert, damit er den sauberen Textlayer trotzdem trifft.
  it("normalisiert Whitespace-Laeufe im Suchbegriff (Doppel-Space, \\n)", () => {
    const items = [{ str: "Neubau einer Feuerwache" }];
    expect(findHighlights(items, ["Neubau \n einer"])).toEqual([
      { itemIndex: 0, start: 0, end: 12 },
    ]);
  });

  // Der gemeldete Fall: die FTS-Suche findet das PDF ueber die Variante
  // "Ostviertel", der Nutzer hat aber "Ost-viertel" getippt. Ohne
  // Trennzeichen-Toleranz gibt es 0 Highlights und der Viewer springt nirgendwo
  // hin (kein Fehler, nichts passiert).
  it("matcht trotz Bindestrich im Suchbegriff (Ost-viertel findet Ostviertel)", () => {
    const items = [{ str: "Das Ostviertel waechst" }];
    expect(findHighlights(items, ["Ost-viertel"])).toEqual([
      { itemIndex: 0, start: 4, end: 14 },
    ]);
  });

  // Gegenrichtung: der Nutzer sucht zusammengeschrieben, das PDF schreibt mit
  // Bindestrich.
  it("matcht trotz Bindestrich im PDF (Ostviertel findet Ost-Viertel)", () => {
    const items = [{ str: "Das Ost-Viertel waechst" }];
    expect(findHighlights(items, ["Ostviertel"])).toEqual([
      { itemIndex: 0, start: 4, end: 15 },
    ]);
  });

  // Silbentrennung am Zeilenende: pdf.js liefert "Ost-" und "viertel" als zwei
  // Items ohne Trenn-Space (hasEOL).
  it("matcht ueber die Silbentrennung am Zeilenumbruch (Ost- / viertel)", () => {
    const items = [{ str: "Das Ost-" }, { str: "viertel waechst" }];
    expect(findHighlights(items, ["Ostviertel"])).toEqual([
      { itemIndex: 0, start: 4, end: 8 },
      { itemIndex: 1, start: 0, end: 7 },
    ]);
  });

  // Weiches Trennzeichen (U+00AD) mitten im Wort: unsichtbar im PDF, aber im
  // Textlayer vorhanden. Es wird weggefaltet (Laenge 0!), der Treffer muss das
  // Original-Zeichen trotzdem mit ueberdecken.
  it("matcht ueber ein Soft-Hyphen im Wort (Ost\\u00ADviertel)", () => {
    const items = [{ str: "Am Ost\u00ADviertel entsteht" }];
    expect(findHighlights(items, ["Ostviertel"])).toEqual([
      { itemIndex: 0, start: 3, end: 14 },
    ]);
  });

  // Rueckmapping-Probe fuer die Nullbreiten-Faltung: ein Begriff NACH dem
  // Soft-Hyphen muss exakt auf seinen Original-Zeichen sitzen (sonst waere der
  // gesamte Rest der Seite um ein Zeichen verschoben markiert).
  it("mappt Positionen NACH einem Soft-Hyphen korrekt zurueck", () => {
    const items = [{ str: "Am Ost\u00ADviertel entsteht" }];
    expect(findHighlights(items, ["entsteht"])).toEqual([
      { itemIndex: 0, start: 15, end: 23 },
    ]);
  });

  // Uebermatching-Schutz: die Trenner-Toleranz zwischen ALLEN Zeichen wuerde
  // bei sehr kurzen Begriffen Rauschen erzeugen ("Bau" faende "B-a-u", aber
  // auch jedes zufaellig getrennte b…a…u). Unter MIN_LEN_FUER_TOLERANZ bleibt
  // deshalb das alte, strenge Pattern.
  it("kurzer Begriff bleibt streng: Bau matcht nicht B-a-u", () => {
    expect(findHighlights([{ str: "B-a-u am Ring" }], ["Bau"])).toEqual([]);
    // …das direkte Vorkommen findet er weiterhin.
    expect(findHighlights([{ str: "Neubau am Ring" }], ["Bau"])).toEqual([
      { itemIndex: 0, start: 3, end: 6 },
    ]);
  });

  it("maps positions back to original chars when folding expands length (ss -> ss)", () => {
    // "Strasse" enthaelt echtes ss -> faltet auf 7 Zeichen (Laengenversatz).
    // Der Term "strasse" muss die 6 Original-Zeichen "Strasse" ueberdecken.
    const items = [{ str: "Straße" }];
    expect(findHighlights(items, ["strasse"])).toEqual([
      { itemIndex: 0, start: 0, end: 6 },
    ]);
  });
});

describe("findEntityHighlights", () => {
  it("markiert die Mentions einer Entität und trägt deren Id am Treffer", () => {
    const items = [{ str: "Neubau einer Feuerwache Kirchfeld in Ahornfeld" }];
    const hits = findEntityHighlights(items, [
      { entityId: "e-3fa2b1c9d4e0", terms: ["Feuerwache Kirchfeld"] },
    ]);
    expect(hits).toEqual([
      { itemIndex: 0, start: 13, end: 33, entityId: "e-3fa2b1c9d4e0" },
    ]);
  });
});

describe("findEntityHighlights (Zeilenumbruch)", () => {
  it("matcht eine Mention, die am hasEOL-Umbruch ohne Trenn-Space bricht (&entity=-Scroll)", () => {
    // pdf.js liefert die Zeilen als getrennte Items OHNE Space dazwischen:
    // "…Feuerwache" + "Kirchfeld…" — die Mention traegt aber ein Space.
    const items = [{ str: "Neubau einer Feuerwache" }, { str: "Kirchfeld" }];
    const hits = findEntityHighlights(items, [
      { entityId: "e-3fa2b1c9d4e0", terms: ["Feuerwache Kirchfeld"] },
    ]);
    expect(hits).toEqual([
      { itemIndex: 0, start: 13, end: 23, entityId: "e-3fa2b1c9d4e0" },
      { itemIndex: 1, start: 0, end: 9, entityId: "e-3fa2b1c9d4e0" },
    ]);
  });
});

describe("findEntityHighlights (Überlappung)", () => {
  it("bei überlappenden Treffern gewinnt die längste Mention (kein Doppel-Highlight)", () => {
    // "Feuerwache Kirchfeld" (Entität A) enthält "Feuerwache" (Entität B):
    // an der Fundstelle [7,27) darf nur der A-Treffer bleiben; das freie
    // "Feuerwache" weiter hinten gehört weiterhin B.
    const items = [{ str: "Neubau Feuerwache Kirchfeld neben der Feuerwache" }];
    const hits = findEntityHighlights(items, [
      { entityId: "e-aaaaaaaaaaaa", terms: ["Feuerwache Kirchfeld"] },
      { entityId: "e-bbbbbbbbbbbb", terms: ["Feuerwache"] },
    ]);
    expect(hits).toEqual([
      { itemIndex: 0, start: 7, end: 27, entityId: "e-aaaaaaaaaaaa" },
      { itemIndex: 0, start: 38, end: 48, entityId: "e-bbbbbbbbbbbb" },
    ]);
  });

  it("dedupliziert überlappende Mentions DERSELBEN Entität (Mention + Name)", () => {
    // Typischer bydoc-Fall: terms = [Mention, kanonischer Name] überlappen sich.
    const items = [{ str: "Neubau einer Feuerwache Kirchfeld" }];
    const hits = findEntityHighlights(items, [
      {
        entityId: "e-3fa2b1c9d4e0",
        terms: ["Neubau einer Feuerwache Kirchfeld", "Feuerwache Kirchfeld"],
      },
    ]);
    expect(hits).toEqual([
      { itemIndex: 0, start: 0, end: 33, entityId: "e-3fa2b1c9d4e0" },
    ]);
  });
});

describe("highlightRect", () => {
  it("maps a hit range to a pixel rectangle via the item transform", () => {
    // transform [a,b,c,d,e,f]: e/f = Ursprung, hypot(c,d) = Fonthoehe. Das
    // Kaestchen reicht eine Unterlaenge (0,2 Fonthoehe) unter die Grundlinie,
    // sonst klebt es an g/p/q und wirkt nach oben verrutscht.
    const transform = [10, 0, 0, 10, 100, 200];
    const rect = highlightRect(transform, /*itemWidthPx*/ 80, "Ostvirtl", {
      start: 2,
      end: 5,
    });
    expect(rect).toEqual({ left: 120, top: 190, width: 30, height: 12 });
  });

  it("yields a zero-width rect for an empty item (no division by zero)", () => {
    const transform = [10, 0, 0, 10, 0, 10];
    const rect = highlightRect(transform, 0, "", { start: 0, end: 0 });
    expect(rect).toEqual({ left: 0, top: 0, width: 0, height: 12 });
  });

  // Proportionalschrift: "i" ist schmal, "M"/"W" breit. Gleichverteilt setzte
  // die Markierung von "Mühle" in "in der Mühle" mitten ins "M"
  // (Abnahme an einem echten PDF) — hier: "ii" (je 2) + "MM" (je 8).
  const breiten: Record<string, number> = { i: 2, M: 8 };
  const miss = (s: string) => [...s].reduce((sum, ch) => sum + (breiten[ch] ?? 5), 0);

  it("setzt die Kanten nach gemessenen Glyphenbreiten, nicht gleichverteilt", () => {
    const transform = [10, 0, 0, 10, 100, 200];
    // Gesamt 20 Einheiten -> 40 px; "ii" = 4 Einheiten = 8 px.
    const rect = highlightRect(transform, 40, "iiMM", { start: 2, end: 4 }, miss);
    expect(rect).toEqual({ left: 108, top: 190, width: 32, height: 12 });
  });

  it("faellt auf Gleichverteilung zurueck, wenn die Messung nichts liefert", () => {
    const transform = [10, 0, 0, 10, 100, 200];
    const rect = highlightRect(transform, 40, "iiMM", { start: 2, end: 4 }, () => 0);
    expect(rect).toEqual({ left: 120, top: 190, width: 20, height: 12 });
  });
});
