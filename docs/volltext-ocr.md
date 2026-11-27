# Volltext und OCR

### Seitendeckel und Extraktions-Timeout sind gekoppelt (seit 2026-08-06)
Der Volltext-Deckel steht auf **60 Seiten** (vorher 15; gemessen: 15,3 % der Vorlagen sind länger, gekappt wurden fast nur Anlagen). Wer den Deckel hebt, **muss `FULLTEXT_EXTRACT_TIMEOUT` mitheben** — sonst läuft pdfminer auf einem langen Text-PDF in den Kill, schreibt ein **leeres** Sidecar, das Dokument gilt damit als Bild-Scan und wandert an Document AI: teuer und inhaltlich falsch.
Ein Test erzwingt die Kopplung, das Warum steht nur hier.
Am stündlichen Job ist der Timeout bewusst auf 120 s gedeckelt (er teilt sich das Job-Budget mit Scrape und Summaries), die vollen 240 s gelten dem Nacht-Rebuild.

### Fett und Durchstreichung leben in einem EIGENEN Artefakt (seit 2026-09-16)
Änderungsanträge arbeiten mit durchgestrichenem Alt-Text und fett gesetztem Neu-Text. `pdfminer.extract_text` liefert reinen Text ohne Font- und Geometriedaten, `normalize_text` plättet danach die Zeilen — beides ist an dieser Stelle schon verloren, und ohne die Unterscheidung liest das Modell den gestrichenen Absatz als Forderung mit.
`pdfmarkup.py` extrahiert denselben Text layout-bewusst (PyMuPDF) nach `<slug>/markup/<docid>.txt`, `build_markup.py` pflegt das Artefakt.

**Warum daneben und nicht darin.** Der Klartext speist ein Dutzend Leser, die ihn roh gegen Regexe und Belegtexte halten: `protokollauszug._ABSCHNITT` segmentiert an „TOP 5" mit `(?=\s)` — `[fett]TOP 5[/fett]` bricht die Marke —, `beschluss_prompt.pruefe_antwort` prüft das Modell-Zitat als Teilzeichenkette, und `summary_prompt.ergebnis_fingerprint` hängt an der Auszug-LÄNGE: Tags im Klartext hätten den gesamten Beschluss-Bestand als überholt markiert und auf eigene Kosten neu erzeugt. Ein Feld tritt neben das alte.

**Woran Durchstreichung erkannt wird.** Fett steht im Font (PyMuPDF-Span-Flag Bit 4). Durchstreichung steht NICHT im Font — Word und LibreOffice exportieren sie als gezeichneten Pfad, einen flachen Balken über der Zeile, genau wie die Unterstreichung, nur höher. Einziges Unterscheidungsmerkmal ist deshalb die Höhenlage relativ zur Zeile (`pdfmarkup._STRICH_BAND`, 0,35 bis 0,72 vom Zeilenoberrand). Gemessen an 300 echten Dokumenten: **73 % der Änderungsanträge** tragen eine erkannte Streichung gegenüber **6 % im Querschnitt** aller übrigen Vorlagen; unterstrichene Abschnitts-Überschriften („Beschluss:", „Sachverhalt:") fallen nicht darauf herein. Wer das Band verschiebt, verschiebt genau diese Trennschärfe.

**Gescannte Vorlagen bleiben außen vor.** Document AI kann Fett und Streichung liefern (`OcrConfig.premium_features.compute_style_info` füllt `Token.style_info.bold`/`.strikeout`), das ist aber ein kostenpflichtiges Premium-Feature auf die heutigen ~1,50 €/1.000 Seiten. `docai_ocr.py` liest weiterhin nur `document.text`; ein Bild-Scan bekommt kein Markup-Sidecar und die Zusammenfassung fällt auf den Klartext zurück. Bewusste Entscheidung, keine Lücke.

**Ein 0-Byte-Markup-Sidecar heißt etwas anderes als beim Klartext.** Dort ist es der `ocr_pending`-Marker, an dem der OCR-Job hängt; hier ist es ein DATIERTER Leer-Marker (`markup-leer` in den Objekt-Metadaten): die Extraktion lief und brachte nichts. Er muss sein, weil sonst ein Bild-Scan oder ein pathologisches PDF **stündlich** neu geladen und neu extrahiert würde — `explorer.json` sortiert neueste zuerst, ein solches Dokument steht also monatelang unter den obersten 60 Kandidaten, und niemand merkt es, weil nichts geworfen wird. Er muss DATIERT sein, weil ein bloß heute kaputtes PDF nicht für immer ohne Markup bleiben darf: nach `LEER_GNADE_TAGE` (7) läuft ein neuer Versuch. Und leer ersetzt nie gefüllt, auch bei `--force` nicht.

### `--all` überschreibt gefüllte Sidecars nie mit leeren
Ein Force-Lauf extrahiert alle Sidecars neu; bei einem Bild-Scan findet pdfminer prinzipbedingt nichts.
Ohne die Regel hätte der Re-Index die 807 per Document AI gefüllten OCR-Sidecars durch leere ersetzt — die gescannten Protokolle wären aus der Volltextsuche gefallen und hätten Stück für Stück neu erkannt werden müssen (erneute Kosten, tagelange Sichtbarkeitslücke, weil 807 Pending das OCR-Job-Budget vielfach sprengen). Bewusst allgemein formuliert statt an `ocr-docs.json` gekoppelt: vorhandener Text schlägt kein Text, egal woher er kam.
Der umgekehrte Weg bleibt offen — mehr Seiten → längerer Text → ersetzen ist ja der Zweck.
**Folge fürs Betreiben:** ein Neu-OCR der Scans mit 60 statt 15 Seiten passiert dadurch NICHT automatisch, das ist eine eigene, kostenpflichtige Entscheidung.
