# PDF-Viewer und Volltextsuche

> Lesen vor Arbeit am PDF-Viewer, am Highlighting oder an der Volltextsuche.

### PDF-Viewer: Lazy Rendering, Findbar, Download.

Der Viewer baut in **zwei
Phasen** auf: Phase 1 legt für jede Seite einen Platzhalter mit korrekter Höhe
an (die Scrollhöhe stimmt damit sofort, und `scrollIntoView` auf eine noch
nicht gerenderte Seite landet an der richtigen Stelle), Phase 2 rendert
Canvas + TextLayer per `IntersectionObserver`, sobald eine Seite in die Nähe
kommt. Einmal gerendert bleibt gerendert. Die **Textextraktion läuft
entkoppelt für alle Seiten sofort** (billig, kein Canvas nötig) — nur so hat
die Findbar ab Sekunde eins die vollständige Trefferliste über das ganze
Dokument. Der **Highlight-Layer hängt bewusst NICHT am Render-Effekt**: eine
Termänderung zeichnet nur die `.pdfhl`-Ebenen neu. Vorher hing der gesamte
Effekt an `termsKey`, jeder Tastendruck hätte das ganze PDF neu gerendert.
Reine Logik in `lib/pdf-lazy.ts` und `lib/pdf-find.ts` (Vitest).

### Findbar nur auf `/pdf`

, nicht im Inline-Viewer der Karte (`showFindbar`).
Mit `q` vorbefüllt, Tippen ersetzt das q-Highlight, `↺` stellt den
Ausgangsbegriff wieder her. Mehrwort = alle Wörter einzeln markiert
(konsistent zur Hauptsuche, die mit AND arbeitet). ⌘F/Strg+F überschreibt
die Browser-Suche — im Viewer sinnvoll, weil die auf ungerenderten Seiten
ohnehin nichts findet. Eingabe 150 ms entprellt.

### Sticky Toolbar

auf `.pdfstage` gescoped. Der Hinweis „bewusst kein
sticky Header" weiter oben gilt für den **Explorer**-Kopf, nicht für die
Viewer-Seite. Nicht scopen ist ein Fehler: derselbe Viewer steckt inline in
den Karten, wo die negativen Ränder die Karte sprengen.

### `/terms`-Endpunkt

(Such-Service, `search_query.highlight_terms`): der
Viewer holt sich die Schreibvarianten des Suchbegriffs, mit Python als
einziger Wahrheit. Bewusst NICHT `build_match_query` — dessen mechanische
Kompositum-Zweiteilungen sind FTS-Recall-Tricks und als Highlight sinnlos.
`lib/highlight-terms.ts` holt sie mit 2 s Timeout und Fallback `[q]`.
Markiert werden nur Varianten, die auf mindestens einer Seite wirklich
treffen (`selectEffectiveTerms`).

### Gescannte PDFs

liegt ein Begriff an, gibt es 0 Treffer und hat das
Dokument über alle Seiten unter 200 Zeichen Textlayer, erscheint ein
ehrlicher Hinweis plus die aufklappbare OCR-Textfassung aus dem Sidecar
(`PdfScanHinweis`). Klar getrennt vom Fall „Text da, Begriff kommt nicht
vor" — dort kein Textfassungs-Angebot.

### Download

client-seitig per `fetch` + Blob mit sprechendem Dateinamen
(`lib/pdf-filename.ts`), der Rückweg URL → Metadaten in
`lib/pdf-doc-meta.ts`. **Sitzungsdokumente dürfen dort weder `betreff` noch
`vorlagennummer` mitbekommen** — `pdfFilename` schaltet darüber ins
Vorlagen-Schema.

### Download mit Markierungen

Ein **zweiter** Knopf neben „PDF speichern", sichtbar nur bei mindestens einem
Treffer; der erste bleibt damit der Weg zur unveränderten Originaldatei.
`lib/pdf-annotate.ts` rechnet die Treffer ins PDF-Koordinatensystem um und
stempelt sie mit **pdf-lib** als Multiply-Rechtecke in die Bytes (Farbe = `.pdfhl`
aus `globals.css`, beide Stellen zusammen ändern). pdf-lib wird erst **im
Klick-Handler** dynamisch geladen — der Viewer selbst kommt ohne aus.

Die **y-Achse kippt**: `highlightRect` liefert dem Viewer CSS-Pixel mit y nach
unten, das PDF zählt y nach oben. Waagerecht ist das Ergebnis dasselbe,
senkrecht liegt die Kästchen-**Unter**kante auf der Grundlinie
(`item.transform[5]`) statt der Oberkante. `highlightRect` blind übernommen
setzt die Markierungen eine Zeile zu tief — im Unit-Test festgehalten.

Erfasst sind **alle** Seiten, auch nie gerenderte: `slot.items` trägt die
Geometrie aus Phase 3, die unabhängig vom Canvas läuft. Die Rechtecke werden
**beim Klick** geholt, nicht beim Rendern, damit die Datei dem Findbar-Stand
entspricht. Verschlüsselte PDFs lehnt pdf-lib ab (`EncryptedPDFError`, bewusst
ohne `ignoreEncryption` — sonst stempelte es stumm Unsinn); der Knopf liefert
dann das Original und sagt das in seiner Statuszeile.

### Bekannte, gewollte Abweichung

Die Findbar durchsucht **alle** Seiten
des PDFs, die Explorer-Volltextsuche nur die ersten 60 (Seitendeckel der
Pipeline). Ein Begriff auf Seite 90 ist also im PDF findbar, über die
Explorer-Suche aber nicht auffindbar.

### Inline-PDF-Viewer mit dynamischem Highlighting.

Die `/pdf`-Route
(`app/pdf/page.tsx`, `dynamic = "force-dynamic"`) ist Ziel des „neuer Tab"-Buttons
aus dem Explorer: Query `src` (Objekt-Key oder volle GCS-URL) + `q` (Suchbegriff).
`src` wird in **`lib/pdf-src.ts`** (`resolvePdfSrc`) gegen den vertrauenswürdigen
Bucket (`PUBLIC_BASE`) geprüft (**SSRF-Schutz**). Die Client-Component
**`app/components/PdfViewer.tsx`** rendert das PDF (pdf.js) und markiert die
Suchbegriffe zur Laufzeit, **ohne die PDF-Bytes anzufassen** — die reinen Helfer
`findHighlights`/`highlightRect` liegen in **`lib/pdf-highlight.ts`** (mit Vitest
getestet, wie `pdf-src.ts`). Der Matcher ist **trennzeichen-tolerant**:
Soft-Hyphen wird weggefaltet, zwischen allen Zeichen darf optional ein
Trenner stehen (Bindestrich-Familie, Space, Item-Grenze). Damit matchen
`Bahnhofsviertel` ↔ `Bahnhofs-Viertel` ↔ `Bahnhofs Viertel` ↔ Silbentrennung über die
Item-Grenze gegenseitig — vorher sprang der Viewer bei `?q=Bahnhofs-viertel` in
einem Dokument mit „Bahnhofsviertel" schlicht nirgendwohin, ohne Fehler und ohne
Meldung (23 von 50 gemessenen Snippets betroffen). Übermatching-Schutz:
`MIN_LEN_FUER_TOLERANZ = 4`, gemessen an den Nicht-Trenner-Zeichen des
**gefalteten** Terms — roh gemessen hätte ausgerechnet `B-a-u` die Schwelle
übersprungen. Überlappende Treffer löst `resolveOverlaps` auf (längster
gewinnt), sonst zählte die Findbar bei Mehrwort-Eingabe denselben Treffer
doppelt.

### Volltextsuche

läuft server-seitig über den Cloud-Run-Service `ratsmonitor-search`
(`NEXT_PUBLIC_SEARCH_URL`), nicht mehr clientseitig via sql.js-httpvfs. Query-Logik +
Infra s. Pipeline-Repo (`../../CLAUDE.md` → `../../docs/infra.md`, Cloud Run Service `-search`).
