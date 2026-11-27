# Plan: Volltextsuche — mehrere Fundstellen-Snippets pro Vorlage + inline-„zur Fundstelle" mit content-matched Sprung

**Status:** geplant, noch nicht implementiert. Nächster Schritt = TDD-Helfer in `lib/fulltext-search.ts`.
**Erstellt:** 2026-07-03. **Entwicklung mit `/tdd` (Pflicht laut CLAUDE.md).**

---

## 1. Ziel / zwei zusammenhängende Wünsche

Die Volltextsuche (FTS5 über httpvfs, Schalter „Volltext" im Explorer) zeigt heute **genau
einen** Snippet pro Vorlage. Zwei Verbesserungen sollen umgesetzt werden:

1. **Mehrere Snippets pro Vorlage.** Kommt der Suchbegriff mehrfach vor, sollen mehrere
   Fundstellen gezeigt werden — und zwar in **beiden** Dimensionen:
   - **Ebene B (mehrere Dokumente):** Begriff steht in der Vorlage *und* in Anlage 3 → beide
     als eigene Fundstelle, jeweils mit Quell-Label („Fundstelle in Anlage: X").
   - **Ebene A (mehrere Stellen im selben PDF):** Begriff kommt im selben Dokument mehrfach
     vor → mehrere Text-Fenster aus diesem einen Dokument.
   - **Cap: max. 5 Fundstellen-Fenster pro Vorlage-Karte** (verteilt über die getroffenen
     Dokumente, siehe Round-Robin unten).

2. **„zur Fundstelle im PDF" öffnet inline statt neuem Tab.** Klick auf eine Fundstelle
   klappt den bestehenden Inline-`PdfViewer` **innerhalb der Karte** auf (kein `target="_blank"`
   mehr) und **springt zur jeweiligen Stelle**. Der separate „neuer Tab ↗"-Link an der
   Haupt-Vorlage-Zeile bleibt unberührt; nur die Snippet-Fundstellen werden inline-only.

### Vom User bestätigte Entscheidungen (Q&A)
- Snippet-Umfang: **„Auch mehrere Stellen je PDF"** (Ebene A **und** B).
- Max. Snippets pro Karte: **5**.
- „neuer Tab" bei den Snippets: **nur noch inline** (kein Zusatz-Tab-Link an den Snippets).
- Sprungziel: **content-matched exaktes Springen** (nicht positional/Nth) — siehe §4.

---

## 2. Ausgangslage (Ist-Zustand, verifiziert)

**Index-Build (Python, Pipeline-Repo, KEINE Änderung nötig):**
- `build_fulltext_db.py` baut FTS5 mit **einer `docs`-Zeile pro PDF-Dokument** (Haupt-Vorlage
  *und* jede Anlage separat, dedupliziert über die URL).
- Spalten der `docs`-Tabelle: `id, doc_id, slug, stadt, vorlagennummer, betreff, rolle, label,
  body, detail_url, pdf_view_url`. → **`body` (voller normalisierter PDF-Text) liegt bereits
  im Index.** Das ist der Schlüssel: für Ebene A muss nichts neu gebaut/hochgeladen werden,
  wir müssen `body` nur mitselektieren.
- FTS: `docs_fts(betreff, body, content='docs', tokenize="unicode61 remove_diacritics 2")`.

**Suche (Frontend):**
- `lib/fulltext-worker.ts` → `searchFulltext(term)` führt die MATCH-Query aus, liefert `Hit[]`.
- `lib/fulltext-search.ts` (rein, Vitest-getestet):
  - `buildMatchQuery` — sichere FTS5-MATCH-Expression (quotet Terme, Prefix-`*`).
  - `buildSearchSql` — SELECT mit `snippet(docs_fts, 1, char(1), char(2), '…', 12)` → **genau
    ein** Snippet-Fenster pro Zeile (FTS5-`snippet()` kann prinzipiell nur eins), `bm25(…,5,1)`
    (betreff 5× über body), `ORDER BY bm25`, `LIMIT 50`.
  - `splitSnippet` — zerlegt den `char(1)/char(2)`-Sentinel-String in Segmente (ungerade =
    Treffer). **Bewusst kein HTML** → `Snippet`-Komponente rendert als React-Text-Children
    (auto-escaped, kein Stored-XSS aus rohem PDF-Text).
  - `bestHitsByVorlage` — reduziert mehrere Dokument-Treffer einer Vorlage auf **den besten
    einen** (kleinster bm25-rank). ← **das ist die Kollabierung, die wir aufbrechen.**
- `Hit`-Typ: `{ id, doc_id, slug, stadt, vorlagennummer, rolle, label, detail_url,
  pdf_view_url, snip, rank }`.

**Rendering (`app/explorer-client.tsx`):**
- Karten-Komponente bekommt heute `hit?: Hit` (der eine beste Treffer). Zeigt:
  - optional Quell-Label bei Anlagen-Treffer,
  - `…<Snippet text={hit.snip} />…`,
  - Link „zur Fundstelle im PDF ↗" = `<a href="/pdf?src=…&q=…" target="_blank">` (neuer Tab).
- Suche-Effekt (~Zeile 663): debounced (200 ms) `searchFulltext(term)` →
  `setFtHits(bestHitsByVorlage(hits))`; `ftHits: Map<vorlageKey, Hit>`.
- Inline-Viewer existiert schon: Toggle „▸ Vorlage (PDF)" → `pdfOpen` → rendert
  `<PdfViewer src={d.pdf_view_url} terms={[q]} />` im `.expand`-Block. `PdfViewer` **scrollt
  bereits automatisch zum ersten Highlight** (`firstHighlight?.scrollIntoView({block:"center"})`).

**PDF-Highlight (`lib/pdf-highlight.ts`, rein):**
- `findHighlights(items, terms)`: verkettet pdf.js-`getTextContent().items[].str` zu einem
  Seiten-String, sucht je Term per **`toLowerCase().indexOf`** (schlichte Substring-Suche,
  KEINE Diacritic-Faltung, KEIN Prefix-Token), gibt **ein `ItemHighlight` je überlapptem
  Item** zurück (ein match über 2 Items = 2 Highlights!), sortiert nach Item/Position.
- `highlightRect(...)` — Treffer-Range → Pixel-Rechteck.

---

## 3. Warum die Snippet-Windowing-Matching-Semantik an `findHighlights` angelehnt wird

Damit die Snippet-Fenster (aus `body`) und die gelben Marker im Viewer (aus pdf.js) inhaltlich
zusammenpassen, nutzt das clientseitige Windowing dieselbe **lowercased-Substring-Semantik**
wie `findHighlights`. FTS macht Prefix (`"klima"*` matcht „klimaschutz"); die Substring-Suche
nach „klima" findet „klima" auch in „klimaschutz" → konsistent. Diacritic-Edge (FTS
`remove_diacritics` matcht „grosse"↔„größe", Substring nicht): **Fallback** = wenn das
Body-Windowing 0 Fenster findet, den garantierten FTS-`snippet()` (`snip`) als einen Snippet
zeigen. Deshalb bleibt `snippet()` in der SQL erhalten.

---

## 4. Kernentscheidung: content-matched exaktes Springen (nicht positional)

**Problem mit „springe zum N-ten Vorkommen" (positional):** Der Snippet-Text kommt aus `body`
(offline via `pdftext` extrahiert + `normalize_text`), die Viewer-Highlights aus pdf.js
`getTextContent()` zur Laufzeit. **Zwei unabhängige Extraktions-Pipelines** → keine Garantie,
dass „das 3. Vorkommen" auf beiden Seiten dasselbe/an gleicher Position ist:
- **Lesereihenfolge** (mehrspaltige Layouts/Tabellen) kann divergieren → „welches ist #3" unklar.
- **Silbentrennung/Reflow:** `normalize_text` fügt evtl. `"Klima-\nschutz"` → `"Klimaschutz"`
  zusammen; in pdf.js existiert dieses Vorkommen so nicht → Zählung ab da verschoben.
- Kopf-/Fußzeilen, Ligaturen (`ﬁ`→`fi`), Soft-Hyphens → +/-1 nur auf einer Seite.
- Zusätzlicher Client-Bug: `findHighlights` zählt **Rechtecke, nicht logische Treffer** (ein
  über 2 Items gesplitteter Treffer = 2 Highlights) → „N-tes Highlight" ≠ „N-tes Vorkommen".
- Fehler wäre **still-falsch** (springt selbstbewusst an die falsche Stelle) = schlechteste UX.

**Lösung: nach INHALT matchen, nicht nach Position.** Der Snippet-Fenster-Text **ist** der
Kontext (`"…Förderung des Klimaschutzes in…"`). Diesen Kontext an den Viewer übergeben; der
Viewer scrollt zu dem Highlight, dessen umgebender Seitentext diesen Kontext enthält.
- Robust gegen Zähl-/Reihenfolge-Drift — es zählt nicht „das 3.", sondern findet *genau den Text*.
- **Graceful degradation:** findet pdf.js den (evtl. reflow-zerlegten) Kontext nicht → Fallback
  auf erstes Highlight. Nie ein selbstbewusst-falscher Sprung.
- Erfüllt „springt zur jeweiligen Stelle" wirklich.

---

## 5. Umsetzung — Datei für Datei

### 5.1 `lib/fulltext-search.ts` (rein, TDD zuerst)
- **`buildSearchSql`**: zusätzlich `d.body AS body` selektieren. `snippet()`-`snip` **bleibt**
  (Fallback, §3). NULL-Alias-Toleranz fürs schmale Proto-Schema beibehalten.
- **`Hit`-Typ**: `body: string | null` ergänzen.
- **NEU `extractSnippets(body, terms, opts)`** → `WindowSnippet[]`.
  - Findet **alle** Vorkommen aller Terme in `body` (lowercased-Substring, wie `findHighlights`),
    Positionen über Terme gemerged + nach Position sortiert (= Dokument-Reihenfolge).
  - Baut je Vorkommen ein Fenster ±`radius` Zeichen (Wort-/Satz-Grenzen sauber schneiden),
    **überlappende Fenster mergen** (mehrere nahe Treffer = ein Fenster mit mehreren Marks).
  - Markiert Treffer mit `char(1)/char(2)`-Sentinels → direkt von `splitSnippet`/`Snippet`
    renderbar (kein HTML).
  - Liefert je Fenster außerdem den **plain Kontext-Text** (ohne Sentinels) als `context`
    fürs content-matched Springen (§4) und `pos` (Body-Offset, für Sortier-/Debugzwecke).
  - `opts`: `{ radius≈60, max }` (max = Sicherheitskappe pro Dokument).
- **NEU `groupHitsByVorlage(hits)`** ersetzt/ergänzt `bestHitsByVorlage`:
  `Map<vorlageKey, Hit[]>` — **alle** getroffenen Dokumente je Vorlage, nach `rank` sortiert
  (bester zuerst). Dedup je Dokument (gleiche `pdf_view_url`) bleibt.
- **NEU `buildVorlageSnippets(hits, terms, {maxTotal:5, radius})`** → flache, gerenderte Liste
  `RenderSnippet[]` je Vorlage: `{ label, rolle, pdf_view_url, snippet (Sentinel-String),
  context (plain) }`.
  - **Round-Robin über die Dokumente** (nach rank): erst je Dokument das beste Fenster, dann
    zweite Runde weitere Fenster, bis `maxTotal=5` erreicht. So bekommen „Vorlage + Anlage"
    beide Sichtbarkeit, bevor ein Dokument alle 5 Slots frisst.
  - Findet `extractSnippets` für ein Dokument 0 Fenster (Diacritic-Edge) → Fallback: dessen
    FTS-`snip` als ein Fenster (context = plain-`snip`).
- **`bestHitsByVorlage`**: entfernen oder als dünner Wrapper behalten? → wird durch
  `groupHitsByVorlage`/`buildVorlageSnippets` ersetzt; alte Tests migrieren.

### 5.2 `lib/fulltext-worker.ts`
- `searchFulltext` bleibt weitgehend gleich; `Hit` trägt jetzt `body`. Kein Verhaltenswechsel
  außer größerem Payload (body wird gezogen — siehe Kosten unten).

### 5.3 `app/components/PdfViewer.tsx`
- Neue **optionale** Prop `jumpToContext?: string`.
- Im Render-Loop pro Seite den bereits verketteten Seitentext (`findHighlights` baut ihn intern;
  ggf. leicht refactoren, sodass der `full`-String + Offsets nutzbar sind) normalisiert gegen
  `jumpToContext` (normalisiert: lowercase, Whitespace kollabiert) prüfen. Treffer → das
  **nächstgelegene Highlight** zu dieser Kontext-Position merken und **dorthin** scrollen statt
  zum ersten. Kein Kontext / nicht gefunden → bisheriges Verhalten (erstes Highlight).
- Achtung: aktuell scrollt der Effekt am Ende zum `firstHighlight`. Neu: zum `targetHighlight`
  (= content-match) mit Fallback `firstHighlight`.

### 5.4 `app/explorer-client.tsx`
- Karten-Prop `hit?: Hit` → **`snippets?: RenderSnippet[]`** (aus `buildVorlageSnippets`).
- Rendern: bis zu 5 Fundstellen-Blöcke, je mit optionalem Quell-Label + `<Snippet>` +
  **Toggle-Button** „▸ zur Fundstelle im PDF" (kein `<a target=_blank>` mehr).
- **State** `openFundstelle: { url: string; context: string } | null` (welcher Snippet-Viewer
  offen ist). Toggle öffnet/schließt; anderer Snippet wechselt `src`/`context`.
- Inline-`<PdfViewer src={openFundstelle.url} terms={[q]} jumpToContext={openFundstelle.context} />`
  in einem `.expand`-Block unter den Snippets. `src` = **getroffenes Dokument** (Vorlage ODER
  Anlage: `hit.pdf_view_url`).
- Suche-Effekt: `setFtHits(groupHitsByVorlage(hits))`; beim Rendern je Vorlage
  `buildVorlageSnippets(ftHits.get(key) ?? [], [q], {maxTotal:5})`. (Alternativ direkt die
  fertigen RenderSnippets in eine `Map<vorlageKey, RenderSnippet[]>` legen.)
- `target="_blank"` an den Snippets entfernen; „neuer Tab ↗" an der Haupt-Vorlage-Zeile bleibt.

### 5.5 `app/globals.css`
- `.ft-jump` von Link- auf Toggle-Button-Stil (analog `.lnk.toggle`, `aria-expanded`).
- Styles für mehrere `.ft-snippet`-Blöcke untereinander (Abstände) + ggf. „+N weitere".

### 5.6 Tests (`lib/fulltext-search.test.ts`, TDD zuerst)
- `extractSnippets`: mehrere Vorkommen → mehrere Fenster; überlappende → gemergt; 0 Vorkommen →
  leer; Sentinel-Marks korrekt; Umlaute/Ziffern; Fenstergrenzen; `context` plain (ohne Sentinels).
- `groupHitsByVorlage`: alle Dokumente je Vorlage, nach rank sortiert, Dedup.
- `buildVorlageSnippets`: Round-Robin-Verteilung, Cap 5, Fallback auf FTS-`snip` bei 0 Fenstern.
- Bestehende `buildSearchSql`-Tests: `body`-Selektion ergänzen, `snippet()`-Fallback bleibt.

---

## 6. Kosten / Risiken (bewusst akzeptiert)
- **`body`-Download:** bis zu 50 Zeilen `body` werden jetzt per httpvfs-Range gezogen
  (heute nur `snippet()`, klein). Für Ebene A unvermeidbar. Mitigation: `LIMIT 50` bleibt,
  clientseitig gescannte Body-Länge kappen (z.B. erste ~200 KB). Öffentliche Demo, moderater
  Traffic → akzeptabel.
- **content-match kann scheitern** (Reflow zerlegt Kontext) → Fallback erstes Highlight
  (nie falsch-sicher).
- **Diacritic-Edge** (FTS matcht, Substring nicht) → Fallback FTS-`snip`.

## 7. Nicht-Ziele / später
- Exakt-Nth positional Springen (verworfen, §4).
- Kein Pipeline-/Index-Rebuild (body liegt schon vor).
- „+N weitere Fundstellen"-Aufklapp über die 5 hinaus: optional, erst wenn gewünscht.

## 8. Konventionen
- **`/tdd`** (Red-Green-Refactor) Pflicht. Reine Logik in `lib/` mit Vitest.
- Vor Next.js-Arbeit relevante Doc in `node_modules/next/dist/docs/` lesen.
- Direkt auf `main` committen (keine neuen Branches), nur wenn/ wann der User Commits will.
- Code-Review-Agent am Ende (statt Fan-out — Änderung ist gekoppelt/sequentiell).
- Snippet-Rendering bleibt XSS-sicher (Sentinels + React-Text-Children, kein
  `dangerouslySetInnerHTML`).

## 9. Wiedereinstieg (nächster Schritt)
1. `/tdd` laden.
2. Tests für `extractSnippets` schreiben (rot) → implementieren (grün).
3. `groupHitsByVorlage` + `buildVorlageSnippets` (Tests zuerst).
4. `buildSearchSql` + `Hit` (`body`) + Worker.
5. `PdfViewer` `jumpToContext`.
6. `explorer-client.tsx` Karte + State + inline-Viewer, `globals.css`.
7. `pnpm test`, dann `agent-browser` (NICHT Playwright) zur UI-Verifikation, Dev-Server laufen lassen.
