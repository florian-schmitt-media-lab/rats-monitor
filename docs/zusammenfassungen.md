# Kurzzusammenfassungen, Beschluss-Status, Protokollauszüge

Die drei LLM-gespeisten Pipelines über den Vorlagen- und Protokolltexten.

### Beschlussvorlagen mit Ergebnis: die Wahrheit steht im PROTOKOLL, nicht in der Beratungsfolge
Sobald eine Beschlussvorlage ihre Beratungsstation passiert hat, wird ihre Kurzzusammenfassung neu erzeugt: aus „Der Rat soll beschließen" wird „Der Rat hat einstimmig beschlossen" (eigener Prompt `BESCHLUSS_PROTOKOLL_PROMPT`, Fallunterscheidung A–F). Der naheliegende Auslöser wäre das Feld `beratungen[].beschluss` („ungeändert beschlossen", „vertagt", „abgelehnt"). **Der trägt aber nicht:** die Beratungsfolge ist ein Snapshot vom Erst-Scrape; der stündliche Lauf liest sie für eine bereits erfasste Vorlage nie erneut (`fetch_meta=False`, dokumentiert in `repair_beratung_status.py`), und eine Vorlage wird fast immer VOR ihrer Sitzung erfasst. Der nächtliche Job `ratsmonitor-beratungen` liest die Beratungsfolge offener Vorlagen inzwischen nach (`docs/sitzungen-termine.md`), aber viele RIS führen dort gar kein Ergebnis.

Bei OParl führt die **Consultation** überhaupt kein Ergebnis; es steht am **Tagesordnungspunkt** (`agendaItem.result`, bei cc-eGov wörtlich die RIS-Werte „ungeändert beschlossen", „vertagt", „zur Kenntnis genommen"), und das Roh-Meeting trägt `agendaItem` eingebettet, dieselbe Antwort, aus der schon die Termin-Karte kommt. `adapter_oparl.ergebnis_map` baut daraus die dritte Karte, ohne Zusatz-Request; `beratungsergebnisse.fuelle_ergebnisse` trägt sie additiv in die Sidecars nach (stündlich beim Erfassen, nachts über `beratungstermine.run`). Der RIM-Dialekt schreibt sein Ergebnis anders (ein Abstimmungssatz mit Doppelpunkt, etwa „einstimmig gefasst:"); das Label wird roh übernommen und erscheint in der Beratungsfolge, ergibt aber bewusst KEINE Status-Pille: keiner dieser Werte steht in `beschluss_prompt.LABEL_ZU_ERGEBNIS`, und eine ungeprüft geratene Zuordnung wäre eine falsche Tatsachenbehauptung über einen Ratsbeschluss.

Der Ausweg ist, die Sitzungsprotokolle selbst auszuwerten (`protokollauszug.py`). Die Zuordnung ist zeichengenau, weil der Protokolltext die Vorlagennummer in der Anzeigeform nennt. Sieben Regeln, die man dem Code sonst nicht ansieht:
1. **Alles vor der ersten TOP-Marke ist Deckblatt und Inhaltsverzeichnis**, und genau dort steht die Vorlagennummer ZUERST. Der Segmentierer beginnt deshalb erst bei der ersten Marke; ohne diese Regel liefert der Auszug das Inhaltsverzeichnis statt der Beratung.
2. **`VO/2026/118` darf `VO/2026/118-1` nicht treffen.** Die Ergänzung ist eine eigene Vorlage und steht meist im direkt folgenden Unter-TOP; ein Präfix-Match vertauschte Beschluss und Änderungsantrag.
3. **Ein abgedruckter Vorschlag ist kein Beschluss.** Nur ein Abschnitt mit Ergebnis-Marker zählt als Behandlung, und der Marker darf NICHT auf das bloße Teilwort „Beschluss" hören: das steckt in „Beschlussvorschlag", und den druckt das Protokoll wörtlich ab, **bevor** es die Beratung protokolliert.
   Ebenso raus ist „Beratungsverlauf", eine Zwischenüberschrift in jedem OParl-Abschnitt; ein Auszug „Zu 4.29 <Betreff> <Nummer> Beratungsverlauf: s." gälte sonst als protokolliert.
   Enthalten bleiben die reinen Stimmenblöcke („Ja-Stimmen : 6 Nein-Stimmen: 9"), die der Landkreis bei Haushaltsvorlagen statt eines Beschlusssatzes druckt.
4. **Der Deckel kürzt Kopf UND Schluss, nie nur den Anfang** (`KOPF_ANTEIL`). Ein Abschnitt ist chronologisch aufgebaut: Überschrift, abgedruckter Vorschlag, Debatte, und **ganz am Ende** die Abstimmung.
   Ein `[:maxlen]` wirft also ausgerechnet das Ergebnis weg und lässt die Debatte stehen.
   Der Kopf muss trotzdem mit: über die Vorlagennummer darin ist der Auszug überhaupt zugeordnet, und ohne Überschrift weiß das Modell nicht, worüber es berichtet.
5. **Ohne Protokolltext, aber mit Ergebnis-Label gilt eine schwächere Stufe** (`beratungsfolge`): der Kontextblock sagt dem Modell dann ausdrücklich, dass es KEIN Abstimmungsergebnis nennen darf; „einstimmig" steht nur im Protokoll.
   Was als Ergebnis-Label zählt, ist eine **Allowlist** (`ERGEBNIS_LABELS`): in dieselbe Spalte schreiben manche RIS den Link-Text des Beschlussdokuments („Beschlusstext VL-31/2026 (öffentlich) … (82 KB)") und ALLRIS zusätzlich die geplante Behandlungsart („Beratung", „Entscheidung", „Kenntnisnahme").
6. **Der Fingerprint entscheidet über die Neuerzeugung, und gleicher Stand heißt immer „nichts tun".** Er deckt Stationen UND Auszüge ab, damit ein Wochen später eintreffendes Protokoll (Stufe `beratungsfolge` → `protokoll`) ebenso auslöst wie eine zusätzliche Station (Vorberatung → Ratsbeschluss). Ein Alt-Eintrag ohne Feld `stand` gilt als auf Stufe 0 erzeugt: ohne Ergebnis bleibt er unangetastet, sonst löste die Auslieferung eine Neuerzeugung des gesamten Bestands aus.
   `pending()` reiht **fehlende vor veralteten** Zusammenfassungen, sonst bräuchte der Nachzieh-Bestand den 25er-Deckel Stunde um Stunde auf und frische Vorlagen verhungerten.
7. **Eine im Fließtext erwähnte Marke schneidet nicht** („… verliest den Antrag zu TOP 5 …"); welche Marken schneiden, regelt der Abschnitt zur Segmentierung unten.

Der fertige Kontextblock liegt zusätzlich als `data/summary-kontext.json`, weil sonst der „Erneut erstellen"-Knopf im Frontend eine beschlossene Vorlage still wieder mit dem Vorlagen-Prompt zusammenfasste; er wandert bewusst NICHT in den `summaries.json`-Eintrag (den liest jede Seitenauslieferung, das Kontext-Artefakt nur die Regenerierungs-Route). Tests: `test_protokollauszug.py`, Ergänzungen in `test_summary_prompt.py`/`test_build_summaries.py`.

### Änderungsanträge: der Modell-Input trägt Fett und Durchstreichung
Ein Änderungsantrag besteht aus durchgestrichenem Alt-Wortlaut und fett gesetztem Neu-Wortlaut; der Unterschied zwischen beiden IST die Nachricht. `pdfminer` liefert an dieser Stelle nur reinen Text, und `normalize_text` plättet danach die Zeilen; das Modell läse den gestrichenen Absatz sonst als Forderung mit. Regel 4 des Antrags-Prompts („durchgestrichene Passagen ignorieren") wäre damit unerfüllbar.

**Quellenreihenfolge, beide Speisewege gleich:** erst `<slug>/markup/<docid>.txt` (mit `[fett]…[/fett]`, `[gestrichen]…[/gestrichen]`), sonst `<slug>/text/<docid>.txt`. Das gilt für den Pipeline-Lauf (`build_summaries`) UND für „Erneut erstellen" (`frontend/app/api/regenerate-summary`), sonst arbeitete der Button mit einem anderen Input als der Nachtlauf.

**Der Bestand wird NICHT neu erzeugt.** `build_summaries.pending()` kennt zwei Auslöser: fehlende Zusammenfassung und geänderter Beratungs-Fingerprint. `prompt_version` wird nur als Herkunft in den Eintrag geschrieben, nirgends verglichen. Ein Bump der Prompt-Version kostet also nichts; bestehende Zusammenfassungen bleiben aber auch ohne Markup stehen, bis jemand sie bewusst erneuert (Rezept in [runbook.md](runbook.md)).

**Tag-Echo-Schutz auf beiden Seiten.** Modelle geben Eingabe-Markup gern wieder aus; ein durchgerutschtes `[fett]` stünde wörtlich in `data/summaries.json` und wörtlich auf der Vorlagenseite (der Renderer kennt nur `**fett**`). Vor dem Speichern räumt deshalb `pdfmarkup.strip_markup` bzw. sein TS-Zwilling `frontend/lib/summary-markup.ts` die Tags ab. Kein Retry: ein zweiter Modellaufruf kostet dasselbe Geld, und der Text ohne Tags ist brauchbar.

Wie das Markup entsteht und woran die Durchstreichung erkannt wird: [volltext-ocr.md](volltext-ocr.md).

### Beschluss-Status: das Urteil ist abgeleitet, der Beleg muss wörtlich sein
Der Explorer filtert Vorlagen nach ihrem Beratungsergebnis („einstimmig angenommen", „mehrheitlich abgelehnt", „empfohlen", „vertagt"). Im RIS steht so ein Feld meist nicht: `beratungen[].beschluss` trägt in vielen Kommunen gar keinen Wert oder nur den Link-Text des Beschlussdokuments, und die Allowlist `ERGEBNIS_LABELS` findet nur wenige Stationen.
Also wird der Status aus den Protokollauszügen erzeugt (`build_beschluss_status.py` + `beschluss_prompt.py`, Artefakt `data/beschluss-status.json`, Schema in `docs/gcs-layout.md`). Sieben Dinge, die man dem Code nicht ansieht:
1. **Zwei Facetten, nicht eine flache Werteliste.** `ergebnis` und `mehrheit` stehen getrennt; „einstimmig angenommen" ist die Kombination zweier Pillen. Eine flache Liste hätte 12+ Chips und für jeden Randfall („einstimmig verwiesen") einen neuen gebraucht.
2. **`empfohlen` ist ein eigener Wert und nie `angenommen`, und das entscheidet NICHT das Modell allein.**
   Die jüngste protokollierte Station ist bei vorberatenen Vorlagen oft eine Vorberatung; sie als Annahme zu führen behauptete eine Entscheidung, die der Rat noch gar nicht getroffen hat.
   Verlassen kann man sich dabei nicht auf den Wortlaut: die ALLRIS-Fachausschüsse des Landkreises **beschließen** laut Protokoll („Abstimmungsergebnis: Einstimmig beschlossen bei 1 Enthaltung"), obwohl Kreisausschuss und Kreistag erst danach tagen. Deshalb schwächt eine deterministische Regel nach dem Modellaufruf ab: **liegt in der Beratungsfolge noch eine DATIERTE Station nach der bewerteten, wird aus `angenommen` ein `empfohlen`** (`build_beschluss_status.ist_vorberatung`); das ursprüngliche Urteil bleibt als `roh_ergebnis` stehen.
   Zwei Ausnahmen: **undatierte Stationen zählen nicht** (sonst kippte ein nichtöffentlicher Verwaltungsausschuss ohne Termine jede Entscheidung), und **eine spätere KENNTNISNAHME zählt nicht**: manche Räte reichen beschlossene Vorlagen anschließend zur Kenntnis durch die Fachausschüsse („Rat, 19.05., Entscheidung" gefolgt von „Schulausschuss, 25.06., Kenntnisnahme"), und ohne diese Ausnahme würden echte Ratsbeschlüsse zur Empfehlung herabgestuft. Fehlt die Angabe in `beratungen[].status` (Session und OParl füllen sie nicht durchgängig), bleibt es bei der vorsichtigen Lesart.
   **Nur `angenommen` wird abgeschwächt**, nicht `abgelehnt`: dafür gäbe es keinen eigenen Wert, und eine Ablehnung im Fachausschuss ist auch als dessen Ablehnung richtig beschrieben. Weil das eine reine Funktion ist, wendet `nachziehen()` sie bei jedem Lauf neu auf den ganzen Bestand an; eine Regeländerung kostet damit **keinen einzigen Modellaufruf** (`--nachziehen` als CLI).
3. **Ein Beleg, der nicht wörtlich im Auszug steht, verwirft die ganze Antwort** (`beschluss_prompt.pruefe_antwort`). Das ist das Anti-Halluzinations-Ventil und ersetzt einen selbstberichteten Konfidenzwert: Modelle sind schlecht kalibriert, ein Substring ist nachprüfbar. Der Prompt verbietet deshalb ausdrücklich Auslassungen („…") und leere Belege; ohne das kam ein großer Teil der Auszüge als `unklar` zurück.
4. **`unklar` wird GESPEICHERT, nicht wiederholt.**
   Ein Auszug ohne lesbares Ergebnis wird durch einen zweiten Modellaufruf nicht besser, kostet aber jede Stunde erneut.
   Ein neuer Versuch kommt nur über einen neuen Auszug oder einen Bump von `SCHEMA_VERSION`, und der ist eine bewusste Kosten-Entscheidung über den ganzen Bestand.
5. **Die Beratungsfolge-Stufe läuft ohne Modell.**
   `ERGEBNIS_LABELS` ist eine Allowlist mit elf festen Werten, also eine Tabellenzuordnung (`LABEL_ZU_ERGEBNIS`, per Kopplungstest an die Allowlist gebunden). Sie behauptet **nie** ein Abstimmungsverhältnis: was im Protokoll steht, weiß die Beratungsfolge nicht.
   **Der RIS-Vermerk verdrängt das Protokoll in zwei Fällen** (`label_stand`): wenn das Protokoll-Urteil `unklar` ist und der Vermerk vom selben oder einem späteren Tag stammt, und wenn der Vermerk strikt JÜNGER ist als die jüngste Fundstelle (die Niederschrift der späteren Sitzung fehlt oft noch). Nie verdrängen „zur Kenntnis genommen" (nicht jede Station trägt ihre Beratungsart) und „ohne Empfehlung". `nachziehen` wendet den `unklar`-Fall auf den gespeicherten Bestand an, ohne Modellaufruf. Das Frontend spiegelt `LABEL_ZU_ERGEBNIS` in `frontend/lib/beratungsergebnis.ts` für die Ergebnis-Pille je Station (Kopplungstest liest die Python-Datei); wer die Tabelle ändert, ändert beide.
6. **„Noch nicht beraten" vs. „beraten, Ergebnis offen" entsteht im FRONTEND**, aus `beratungen[].sitzungsdatum` gegen das heutige Datum (`frontend/lib/beschluss-status.ts`). In Python vorberechnet wäre der Wert morgens bis zu 14 Stunden falsch (die Pipeline steht von 18 bis 8 Uhr still), und er müsste für **alle** Vorlagen im Artefakt stehen statt nur für die entschiedenen.
   Es zählt, ob IRGENDEINE Station zurückliegt, nicht die letzte: eine Vorlage, die im Ausschuss war und im Rat noch aussteht, ist beraten. Undatierte Stationen entscheiden nichts.
7. **Der Fundstellen-Index sammelt auch für Anträge und Änderungsanträge** (`summary_prompt.PROTOKOLL_INDEX_ARTEN`); ein abgelehnter Fraktionsantrag ist journalistisch der interessanteste Fall.
   Für die Zusammenfassungen ist das folgenlos (`build_summaries.stand_fuer` prüft weiterhin `PROMPTS_PROTOKOLL`). ABER: `protokollauszug.gescannt` friert die Auswertung ein, ein Protokoll wird genau einmal durchsucht. Wer weitere Arten aufnimmt, muss einmal `build_summaries.py --rebuild-protokolle` fahren, sonst fehlt der Bestand still.
Der Status wird **nicht** vom Explorer-Index getragen: `data/beschluss-status.json` ist ein eigenes, schlankes Artefakt mit Server-Join in `app/explorer/page.tsx` (Muster `summaries.json`). `beleg`/`pdf_url` schneidet der Loader für den Explorer ab und reicht sie nur an die Vorlagen-Detailseite; `explorer.json` geht an jeden Client und ist die erklärte Skalierungswand.
Fehlt das Artefakt, verschwindet die Filtergruppe ganz; sie mit lauter „noch nicht beraten" zu füllen wäre eine falsche Tatsachenbehauptung über den gesamten Bestand.
Tests: `test_beschluss_prompt.py`, `test_beschluss_status.py`, `frontend/lib/beschluss-status.test.ts`.

### Der Auszug ist der Abschnitt, und er hat einen eigenen Doktyp
Ein Protokollauszug ist das Protokoll EINES Tagesordnungspunkts bzw. EINER Vorlage.
Die RIS veröffentlichen ihn Wochen vor der vollständigen Niederschrift, und bei manchen Familien ist er die einzige Protokollquelle überhaupt: die Ausschüsse eines OParl-Portals liefern oft kaum ein `resultsProtocol`, aber Hunderte Auszüge. Acht Dinge, die man dem Code sonst nicht ansieht:
1. **Kein RIS nennt das Ding „Auszug".** OParl/cc-eGov hängt es als `agendaItem.resolutionFile` an den TOP und beschriftet es „Sammeldokument öffentlich"; erst der Dateiname (`<datum>  TOP 2 SAO.pdf`) und der Inhalt verraten es, der wörtlich mit „P R O T O K O L L A U S Z U G" überschrieben ist.
   RIM nennt dieselbe Datei „Beschlusstext (<Betreff>)", andere RIS „Beschlusstext <Vorlagennummer> (öffentlich) <Gremium> <Datum>", SessionNet „Auszug Protokoll TOP 4".
2. **Die Auszug-Erkennung schlägt als EINZIGE Regel den Marker-Vorrang** (`doktypen._AUSZUG_RE`). Bersenbrück hängt seinen Auszügen denselben Marker `PRO` an wie der Niederschrift.
   Gewänne der Marker, wäre ein Auszug systemweit ein Vollprotokoll: er löste die `pending_protocols`-Worklist auf (das echte Protokoll alarmierte danach nie mehr) und verdrängte in `protokollauszug` die Beschlussübersicht als Fundstellen-Quelle.
   Genau deshalb ist der eigene Doktyp die halbe Lösung.
3. **`Beschlusstext` ist keine Beschlussübersicht.**
   Die Übersicht listet die Ergebnisse der GANZEN Sitzung, der Beschlusstext gehört zu einer Vorlage.
   Beide ss/ß-Schreibweisen zählen: manche Portale schreiben durchgehend „Beschlußtext", und die ß-Form fiele sonst durch `"beschluss" in label` hindurch nach `sonstige`.
4. **Ein Auszug wird NICHT segmentiert.**
   `protokollauszug.abschnitte()` schneidet an `TOP 5`/`Zu 5.2` und wirft alles davor weg; ein Auszug hat aber oft gar keine solche Marke (manche nummerieren „4.1", andere „3."), und er IST bereits der Abschnitt.
   Zugeordnet wird über eine Kette mit drei Stufen: Vorlagennummer im **Label** (manche RIS schreiben sie dorthin), Nummer im **Kopf des Textes** (cc-eGov, `KOPF_FENSTER` wie beim Vollprotokoll), **Betreff im Label** (RIM nennt nirgends eine Nummer, deshalb baut `adapter_oparl.auszug_docs` das Label aus TOP-Nummer und Betreff neu). In jeder Stufe gilt: mehr als ein Treffer heißt kein Treffer.
5. **Je Vorlage und Sitzung bleibt höchstens EINE Fundstelle** (`_QUELLEN_RANG`): Vollprotokoll schlägt Auszug schlägt Beschlussübersicht.
   Sobald die Niederschrift Wochen später eintrifft, liegen beide vor; derselbe Beschluss zweimal im Modell-Input ist genau das, was `_protokoll_dokumente` vermeidet.
   Eine Fundstelle ohne Feld `quelle` ist ein Alt-Eintrag und zählt als Protokoll; der Bestand bleibt damit unberührt.
6. **Auszüge sind KEIN Abo-Kandidat und stehen NICHT im Heute-Feed.**
   Die Kandidaten-Id ist `<sitzung>#<doktyp>`; eine große Ratssitzung bringt Dutzende Auszüge mit, die alle dieselbe Id trügen, und inhaltlich ist der Auszug die Vorlage plus ihr Ergebnis, die ohnehin im Korpus steht.
   Im Feed wären es Dutzende gleich aussehende Einträge an einem Tag.
   Der Beschluss erreicht die Redaktion über die neu erzeugte Kurzzusammenfassung der Vorlage; auffindbar bleiben die Auszüge über die Explorer-Pille, die Sitzungsseite und die Volltextsuche.
7. **Ein Doktyp-Wechsel heißt UMZIEHEN, nicht nur umetikettieren.**
   Der Objekt-Key trägt den Doktyp (`s3util.sitzungsdok_key`), ein Auszug liegt also woanders als ein Protokoll.
   Ohne Umzug lüde der nächste Lauf dasselbe PDF ein zweites Mal unter dem neuen Key, und weil `build_fulltext_db` den Bucket ENUMERIERT, stünde es doppelt in der Volltextsuche.
   `repair_protokollauszuege.py` kopiert PDF **und Text-Sidecar** und räumt das Alt-Objekt weg; den Sidecar wegzuwerfen hieße bei einem gescannten Auszug, die Document-AI-Erkennung erneut zu bezahlen.
8. **`merge_new` ERSETZT die Dokument-Liste einer Sitzung.**
   Ein Backfill, der nur die Auszüge weiterreicht, wirft Niederschrift, Einladung und Tagesordnung derselben Sitzung aus dem Index.
   `_laden` schickt deshalb alle Dokumente durch `fetch_sitzungsdokument` (die bekannten liegen in GCS und liefern `skipped=True`, ohne Download). Tests: `test_doktypen.py`, `test_protokollauszug.py`, `test_adapter_oparl.py`, `test_repair_protokollauszuege.py`, `test_abo_korpus_sitzung.py`, `frontend/lib/sitzungen.test.ts`, `frontend/lib/heute.test.ts`.

### Prompts je Vorlagenart (Stand `oss-v7-basis`)
Drei Rollen-Prompts in `summary_prompt.py`, ausgewählt über `PROMPTS` und `PROMPTS_PROTOKOLL`:

| Vorlagenart | Prompt |
|---|---|
| Antrag, Änderungsantrag | `SUMMARY_PROMPT` (Änderungsanträge über Sonderregel 4: Parsing-Modus, Pflicht-Kennzeichnung) |
| Beschlussvorlage, Mitteilungsvorlage | `BESCHLUSSVORLAGE_PROMPT` (geschrieben für „Beschluss-, Informations- oder Mitteilungsvorlage“) |
| Beschlussvorlage mit Beratungsergebnis | `BESCHLUSS_PROTOKOLL_PROMPT` (zweite Registry, Fallunterscheidung A–F) |
| Anfrage, Sitzungsvorlage, Vorlage, Allgemeine Vorlage, Tischvorlage, Orientierungsvorlage, Berichtsvorlage, Bericht, Bericht des Bürgermeisters, Personalvorlage | keiner, also keine Kurzzusammenfassung |

Warum die letzte Zeile leer bleibt: eine Anfrage fordert nichts und beschließt nichts, der Antrag-Prompt machte daraus eine Forderung. „Sitzungsvorlage“ heißt in manchen RIS jedes Papier einer Sitzung, auch ein Fraktionsantrag, den der Beschlussvorlagen-Prompt der Verwaltung zuschriebe. Berichte bestehen oft nur aus der Ankündigung eines mündlichen Berichts, und dafür hat keiner der Prompts einen Notausgang. Lieber keine Zusammenfassung als eine erfundene. Wer eine dieser Arten aufnehmen will, trägt sie in `PROMPTS` ein; die Kopplungstests (Fettung, `{GEBIET}`) laufen dann automatisch mit.

**Ein Bump von `PROMPT_VERSION` erzeugt NICHTS neu.** `pending()` kennt nur „Text fehlt" und „Beratungsstand-Fingerprint abweichend"; `prompt_version` wird geschrieben, aber nirgends verglichen. Neue Prompts gelten also nur für neu eintreffende Vorlagen. Wer den Bestand erneuern will, braucht einen eigenen Mechanismus (Einträge leeren), nicht den Versions-Bump.

**`beschluss_prompt.STATUS_ARTEN` hängt an `PROTOKOLL_INDEX_ARTEN`**, nicht an `PROMPTS` (Beschlussvorlage, Antrag, Änderungsantrag): dieselbe Frage („trägt dieses Papier eine Entscheidung?"), und aus genau dessen Fundstellen entsteht der Status. Hinge er an `PROMPTS`, reihte die Facette „Beschluss-Status" jede Mitteilungsvorlage als „offen" ein, obwohl sie nie beschlossen wird.

### Der Rollentext ist regional
Der Rollentext stand bis v7 fest auf „Stadt und Landkreis Osnabrück“. Das war nie eine Stilfrage: ein großer Teil der Kommunen liegt in anderen Regionen, und für sie behauptete die Rolle eine Ortskenntnis, die das Modell nicht haben konnte. Dazu zählte die Verwaltungs-Zuordnungsregel nur Gebietskörperschaften der Region Osnabrück auf. Seither nennt sie die Körperschaftsarten (Stadt, Gemeinde/Samtgemeinde, Amt, Landkreis) ohne Ortsbeispiele.

Jeder Prompt trägt den Platzhalter `{GEBIET}`. Vier Regeln dazu:
- **Gefüllt wird in `build_input`, nicht in `prompt_for`.** Beide Wege in den Modell-Input laufen durch `build_input` (Vorlagen-Prompt und Protokoll-Prompt aus `build_summaries.stand_fuer`), `prompt_for` nur einer davon. `build_summaries.run` setzt zusätzlich explizit ein, weil es dort den Record und damit den Slug hat; `mit_gebiet` ist idempotent, der zweite Durchlauf ändert nichts.
- **Ein unbekannter Slug bekommt NIE einen fremden Regionstext**, sondern `GEBIET_UNBEKANNT` („deiner Region"). Eine neu angeschlossene Kommune soll unspezifisch klingen, nicht falsch.
- **Die Karte ist vollständig und per Kopplungstest gebunden.** `GEBIETE` führt alle Slugs explizit (ab Werk 27); `test_summary_gebiete.test_gebiete_karte_deckt_genau_die_registrierten_kommunen` prüft sie gegen die `CITIES`-Registries aller Adapter. Eine neue Kommune fällt damit als roter Test auf und nicht als stille Fehlrolle.
- **Das Artefakt bleibt abwärtskompatibel.** `data/summary-prompt.json` trägt `prompts` weiterhin mit eingesetztem `GEBIET_DEFAULT` und daneben additiv `prompt_templates` + `gebiete`; ein Frontend ohne Platzhalter-Kenntnis baut damit exakt den Input von v7, statt den Platzhalter wörtlich ans Modell zu schicken. Die Frontend-Seite der Regel liegt in `frontend/lib/summary-prompt-artifact.promptFuerVorlage` (eine Funktion, nicht in der Route) und trimmt die Vorlagenart wie die Python-Seite.

Tests: `test_summary_gebiete.py`, `test_summary_prompt.py`, `test_build_summaries.py`, `test_beschluss_prompt.py`, `frontend/lib/summary-prompt-artifact.test.ts`.

### Die Pflicht-Fettung gilt für alle Prompts
Die Einzig-Fettung ist der Lese-Einstieg im Frontend: genau ein Begriff je Zusammenfassung steht fett, der Rest ist Fließtext. Ein Prompt ohne jede Fettungsregel liefert praktisch keine Fettung; das Modell hält sich exakt an das, was dort steht.

**Die Regel hängt an den Registries, nicht an einer Liste.** `test_jeder_registrierte_prompt_verlangt_die_pflicht_fettung` läuft über `summary_prompt.PROMPTS` **und** `PROMPTS_PROTOKOLL` (gleiche Schleife wie die Gebiets-Kopplungstests) und fällt rot, sobald ein Prompt ohne Fettungssatz dazukommt. Ein fehlender Satz fällt ohne Test niemandem auf.

**Der zweite Speiseweg hängt am Artefakt, nicht am Deploy.** Einen TS-Spiegel des Prompt-Texts gibt es nicht: „Erneut erstellen" (`frontend/app/api/regenerate-summary`) liest den Prompt je Vorlagenart aus `data/summary-prompt.json`. Das Artefakt schreibt `build_summaries.run` bei jedem Nicht-Dry-Run-Lauf automatisch mit, `--publish-prompt` ist nur die Abkürzung. Zwischen Deploy und erstem Stundenlauf regeneriert der Button also noch mit dem alten Text.

**Pflichten werden positiv ausgesprochen.** Dieselbe Lehre wie bei der `MARKUP_LEGENDE` (s. Abschnitt zu den Änderungsanträgen): eine Fassung „übernimm keine Fettung aus dem Eingabetext" kostete einen guten Teil der Pflicht-Fettungen. Eine Verbotsformulierung zieht das Verbotene in den Kontext.

### Die drei Pässe fragen parallel und schreiben seriell

Kurzzusammenfassungen (`run` und `erneuern`), Beschluss-Status und Sitzungsvorschau rufen das Modell über `llm_pool.geordnet`: bis zu sechs Aufrufe gleichzeitig (`LLM_WORKERS`, sonst `WORKERS`; `1` = seriell). Parallel läuft nur die Arbeit je Item (Sidecar lesen, Modell fragen). Zähler, Log-Zeilen und Schreibvorgänge bleiben im Hauptthread und in der Reihenfolge von `pending()`; ein serieller und ein paralleler Lauf schreiben dasselbe (`test_llm_paesse_parallel.py`, mit Kontrolle gegen vertauschte Zuordnung).

- **Warum nicht parallel schreiben:** `_write_entry` und `s3util.cas_update` sind CAS-sicher gegen verlorene Updates, schreiben aber jedes Mal das ganze Artefakt. Sechs Threads am selben Objekt verbrauchten sich gegenseitig die fünf Konflikt-Runden und liefen in GCS' Schreibrate je Objekt (etwa einmal pro Sekunde), deren 429 keiner der Schreibwege abfängt.
- **Fehler je Item:** `OpenAIError`/`LLMError` kommt als Wert aus dem Worker und wird an der Stelle seines Items gezählt; die Nachbarn laufen weiter. Jede andere Ausnahme bricht den Pass an derselben Stelle ab wie seriell; noch wartende Items werden dann nicht mehr gestartet.
- **Sitzungsvorschau:** Die Auswahl bis zum Deckel (Regel 4 unten, zählt Modellaufrufe) bleibt seriell, weil erst das Sidecar zeigt, ob ein Kandidat einen Aufruf braucht. Parallel laufen danach nur die Modellaufrufe.
- **Rate-Limit:** Ein 429 schwenkt still auf `OPENAI_API_KEY_BACKUP` (`openai_client`); einen eigenen Retry mit Backoff gibt es nicht, ein doppelt gescheitertes Item holt der nächste Lauf nach.

### Sitzungsvorschau aus der Einladung (ohne Prompt im Open-Source-Stand)
Ein Relevanz-Radar je Sitzung („worüber wird nächste Woche gestritten"), keine Zusammenfassung eines Sachverhalts. **Der Prompt passt in keine Registry:** eine Einladung ist keine Vorlage. Sie trägt keine `vorlagenart`, steht nicht in `explorer.json`, sondern als `dokumente[]`-Eintrag mit `doktyp == "einladung"` in `sitzungen.json`, und sie hat weder Beratungsfolge noch Protokollauszug, die drei Dinge, an denen `build_summaries.run` von oben bis unten hängt.

**Im Open-Source-Stand ist `summary_prompt.EINLADUNG_PROMPT` leer (`None`).** `build_sitzungs_summaries.run` bleibt dann aus, auch mit gesetztem `SITZUNGS_SUMMARY_FENSTER_TAGE`, und `build_einladung_input` wirft `ValueError`. Wer die Vorschau betreiben will, trägt dort einen eigenen Rollentext ein: mit `{GEBIET}` und mit einem Ausgang, der bei einer Tagesordnung ohne Thema genau `KEINE VORSCHAU` antworten lässt (Regel 7 unten). Die Pass-Mechanik ist vollständig und getestet (die Tests laufen mit einem Test-Rollentext).

Deshalb ein eigener Pass: `build_sitzungs_summaries.py`, eigenes Artefakt `data/sitzungs-summaries.json` (Schema in `docs/gcs-layout.md`), eigene Failure-Domain, eigener Deadman. Geteilt wird alles Teilbare: der Sidecar-Leser aus `build_summaries`, die Key-Ableitung aus `build_fulltext_db` (`_session_docid` + `_text_key`, die EINZIGE Stelle, an der ein Sitzungs-Sidecar-Key entsteht), der CAS-Schreibweg aus `s3util` und das Modell samt Deckel aus `openai_summary.generate_from_input`.

Sieben Regeln, die man dem Code sonst nicht ansieht:
1. **Eigener Input-Rahmen.** `summary_prompt.INPUT_PREFIX` behauptet wörtlich „GENAU EINER Ratsvorlage", hier wäre das gelogen. `build_einladung_input` setzt stattdessen eine Kopfzeile aus Gremium, Kommune und ausgeschriebenem Termin (der Index weiß das sicher, die PDFs nennen es unterschiedlich zuverlässig) und danach je Dokument einen benannten Block; ohne die Trennung liest das Modell einen Nachtrag als Fortsetzung der ersten Tagesordnung. Gedeckelt auf `MAX_EINLADUNGEN = 3`.
2. **Das Fenster hängt am SITZUNGSDATUM, und `0` heißt PASS AUS.** Einladungen tragen strukturell kein `freigabedatum`; das Sitzungsdatum ist zugleich das journalistisch richtige Kriterium. Anders als `SUMMARY_MAX_ALTER_TAGE` (wo 0 „keine Bremse" heißt) schaltet `SITZUNGS_SUMMARY_FENSTER_TAGE=0` den Pass ab; ein vergessenes Env wäre sonst der stille Erstlauf über alle Einladungen. Und der Ausstieg passiert **vor jedem I/O**: `sitzungen.json` ist groß.
   Eine Sitzung **ohne** Datum fällt raus (anders als bei den Vorlagen, wo ein fehlendes Datum drin bleibt): sie kann weder im Radar stehen noch in der Bremse.
3. **Der Fingerprint ignoriert die Tagesordnung.** Der Sitzungskalender-Job schreibt `tops`/`tops_stand` mehrmals täglich; hinge die Neuerzeugung daran, entstünden täglich Hunderte Vorschauen neu. Er hängt am Termin und an der Menge der Einladungs-Dokumente. Folge und Preis: die Vorschau beschreibt den Stand der EINLADUNG, nicht den der aktuellen Tagesordnung; die Sitzungsseite schreibt deshalb „aus der Einladung" über die Kachel und zeigt die Tagesordnung darunter als aktuelleren Stand.
4. **Der Lauf-Deckel zählt Modellaufrufe, nicht Kandidaten.** `build_summaries` nimmt `pending()[:limit]`, dort brauchen übersprungene Records den Deckel auf. Stünden hier 25 Bild-Scans am Kopf der nach Sitzungsnähe sortierten Liste, entstünde nie eine Vorschau, und der Deadman meldete trotzdem „gesund".
5. **`zu_kurz` wird GESPEICHERT, „kein Text" nicht.** Unter `MIN_ZEICHEN` (400 Nicht-Whitespace-Zeichen) liegt das reine Anschreiben ohne Tagesordnung; ein zweiter Modellaufruf macht es nicht länger, kostet aber jede Stunde erneut (dieselbe Abwägung wie `unklar` beim Beschluss-Status). Ein fehlendes Sidecar dagegen kommt per Document AI nach und bleibt offen.
6. **Nichtöffentliche Sitzungen (`oeffentlich == 0`) bleiben draußen, `None` nicht.** Ihre Einladung nennt nur Überschriften („Grundstücksangelegenheit"); daraus wird keine Vorschau. `None` ist keine Aussage (die meisten Adapter füllen das Feld gar nicht) und zählt deshalb als öffentlich.
7. **Ohne ein einziges Thema gibt es keine Vorschau, und das ist eine Regel im Prompt, kein Filter im Code** (`KEINE_VORSCHAU`). Typischer Fall: ein Ausschuss lädt zu einer Sitzung aus reinen Formalia (Begrüßung, Feststellung der Tagesordnung, Protokollführung, Einwohnerfragestunde, Anfragen) plus einem einzigen nichtöffentlichen Punkt „Grundstücksangelegenheiten". Ohne Ausgang füllt das Modell die Lücke mit genau diesem Rauschen, macht den nichtöffentlichen Punkt zur Nachricht und erfindet eine Begründung dazu.
   Der Pass erkennt die Abwink-Antwort über `_winkt_ab` (Gleichheit der GANZEN Antwort, nicht Substring: eine Vorschau, die den Begriff erwähnt, bleibt eine Vorschau) und speichert einen Marker `{uebersprungen: "kein_thema"}`.

**Der Deadman pingt NICHT, wenn der Pass abgeschaltet ist** (`lauf_gesund` prüft `aus`). Fiele `SITZUNGS_SUMMARY_FENSTER_TAGE` weg (vergessenes Env, frisch deployter Job), stünde der Pass still und der Check bliebe grün: genau die Defektform, die er fangen soll. Wer ihn bewusst abschaltet, pausiert den Check.

**Offen und bewusst nicht gebaut:** der Heute-Feed zeigt den Einladungs-Eintrag weiterhin ohne Vorschautext (`lib/summary-ui.zusammenfassungsDoc` gibt für Sitzungsdokumente `null` zurück, damit „Neu erstellen" nicht auf eine Sitzungs-Id losgeht), und die Abo-Mail ebenso. Beides sind Ausgabewege desselben Sachverhalts; wer sie nachzieht, braucht in `Summary.tsx` ein Flag „nicht regenerierbar", weil `/api/regenerate-summary` nur Vorlagen kennt.

Tests: `test_build_sitzungs_summaries.py`, `test_einladung_prompt.py`, `test_openai_summary.py`, `frontend/lib/sitzung-detail.test.ts`, `frontend/lib/loader-statisch.test.ts`.

### Das Archiv bekommt Zusammenfassungen auf Zuruf, nicht auf Vorrat
`SUMMARY_MAX_ALTER_TAGE` (am `-incremental`-Job, rollierend, Default 0 = aus) hält ältere Vorlagen aus dem stündlichen Lauf heraus. Das ist eine Kostenentscheidung, keine Lücke: niemand weiß, ob jemand diese Altvorlagen je aufschlägt. Ohne bekanntes Freigabedatum wird zusammengefasst (ALLRIS classic und regisafe führen gar keins). Die Bremse muss dauerhaft am Job hängen: `pending()` reiht fehlende Zusammenfassungen vor veralteten, ein einmal ausgelassenes Archiv holte der stündliche Lauf sonst still nach. Fundstellen-Index und Kontext-Artefakt entstehen weiter aus dem ungefilterten Bestand (`test_summaries_alters_bremse.py`).
Wer im Archiv auf eine konkrete Vorlage stößt, holt sich ihre Zusammenfassung einzeln: ein Knopf auf der Karte und der Detailseite, derselbe Endpunkt `POST /api/regenerate-summary`, derselbe Prompt, dasselbe Modell. **Die Bremse bleibt am Job**; die Ausnahme hängt an einem Menschen, der klickt. Sechs Dinge, die man dem Code sonst nicht ansieht:
1. **Der Anlass wird ABGELEITET, nie behauptet.** `feedback-record.summaryAnlass` liest, ob im Bestand schon Text steht; der Client schickt nur `{ vorlageId, feedback? }`. Erzeugt ein Kollege dieselbe Zusammenfassung zwischen Seitenaufbau und Klick, ist es korrekt eine `neuerstellung` und das Protokoll trägt alt/neu. Ein Modus-Flag im Body wäre eine Client-Behauptung über Serverzustand.
2. **Die Liste der erzeugbaren Vorlagenarten reist über `/api/auth/me`**, nicht als Prop von der Seite. Sie kommt aus `summary_prompt.PROMPTS` über das publizierte Artefakt (`zusammenfassbareArten`), darf also keine TS-Kopie sein. Der naheliegende Weg, `getSummaryPromptArtifact()` in `explorer/page.tsx`, hätte `/explorer` still das Vorrendern genommen, weil der Loader mit `cache: "no-store"` liest (`lib/loader-statisch.test.ts` hält genau das für die anderen Loader fest). In einem Route-Handler kostet der Cookie-/no-store-Zugriff nichts, und `AppChrome` holt die Antwort ohnehin einmal je Seitenaufbau.
3. **Für Arten ohne Prompt erscheint gar nichts** (Anfrage, Sitzungsvorlage, Berichte und weitere, s. „Prompts je Vorlagenart“). Ein Knopf, der beim Klick in einen 400er läuft, wäre schlechter als keiner. Die Route prüft trotzdem weiter serverseitig.
4. **Ein Bild-Scan ohne Texterkennung ist ein Sachverhalt, kein Fehler.** Für ihn hat die OCR-Bremse (`OCR_MAX_ALTER_TAGE`) nie einen Sidecar erzeugt, und daran ändert der zehnte Klick nichts. Die Route antwortet deshalb mit `code: "kein_volltext"`, die Ansicht nimmt den Knopf weg und lässt nur den Hinweis stehen (`deuteErstellungsFehler`); sonst verbrennt jeder Versuch einen Rate-Limit-Slot.
5. **Der `stand` wird mitgeschrieben, sonst zieht der Nachtlauf nach.** Eine on demand erzeugte Archiv-Vorlage fällt zwar schon durch `juenger_als` aus der Auswahl; der durchgeschriebene Fingerprint hält sie zusätzlich aus der „veraltet"-Gruppe von `pending()` heraus, falls die Bremse je fällt.
6. **`summaries.json` geht mit `max-age=300` raus; der Server sieht eine frisch erzeugte Zusammenfassung also bis zu fünf Minuten lang nicht.** `revalidatePath` und `bustSummariesCache` helfen dagegen nicht, weil der Loader denselben gecachten GCS-Gegenstand zieht. Sichtbare Folgen: die Detailseite zeigt nach einem Reload in diesem Fenster wieder den Knopf (der Sofort-Zustand in der Komponente stimmt), und ein zweiter Klick darin wird als `erstellung` protokolliert. Deshalb hängt `buildSummaryInput` den Block „Eine vorherige Version dieser Zusammenfassung war" **nur an, wenn es sie wirklich gibt**.
Die Invalidierung listet `lib/summaries-invalidierung.zuInvalidierendePfade` an einer Stelle auf (`/`, `/explorer`, `/api/explorer-archiv`, über den die Archiv-Vorlagen ausgeliefert werden).
Analytics zählt beide Anlässe unter `summary_regenerated` mit `detail.anlass` (Muster `pdf_opened`/`weg`). In `/feedback` tragen die Vorgänge getrennte Etiketten (`summary-erstellung` / `summary-regeneration`).
Tests: `frontend/lib/summary-ui.test.ts`, `summary-prompt-artifact.test.ts`, `feedback-record.test.ts`, `summary-input.test.ts`, `summaries-invalidierung.test.ts`.

### Segmentierung der Protokolle: welche Marke schneidet
`protokollauszug` zerlegt ein Vollprotokoll an seinen TOP-Marken in Abschnitte und ordnet jeden Abschnitt über die Vorlagennummer in seinem Kopf einer Vorlage zu. Zwei Fehlerbilder sind teuer: ein Querverweis, der als Überschrift gelesen wird, schneidet einen Abschnitt vor seinem Ergebnis ab, und der abgeschnittene Rest wird zu einem Geister-Abschnitt, der über eine im Beschlusstext zitierte Nummer der falschen Vorlage ein Urteil vererbt (etwa einer Beschlussvorlage das „Mehrheitlich abgelehnt" ihres Änderungsantrags). Die Regeln:

1. **Nur der vorherrschende Dialekt schneidet** (`protokollauszug._marken`). Ein Protokoll gliedert mit genau einem Dialekt („TOP 5", „Zu 5.2", …); wo zwei vorkommen, ist der seltenere der Querverweis („Siehe TOP 3.4") oder die Anwesenheitsliste („… bis einschl. TOP 7 ö.T."). Bei Gleichstand bleiben beide stehen.
2. **Verweis-Einleiter entwerten die Marke**, falls der Verweis den vorherrschenden Dialekt benutzt: `s.`, `sh.`, `vgl.`, `siehe` und die belegten Verschreiber `Ziehe`/`Seihe`. Bewusst NICHT die Präpositionen: „zu"/„unter"/„wie" kosteten echte Überschriften der Form „TOP 7 <Betreff> Vorlage: <Nummer>".
3. **Die Vorlagennummer muss in der ÜBERSCHRIFT stehen, nicht im Fließtext** (`protokollauszug.kopf_ende`). `KOPF_FENSTER` allein reicht nicht: ein Änderungsantrag nennt die Ursprungsvorlage oft im BESCHLUSSTEXT („… (Anlage zur Vorlage VO/2026/123) …"), noch im 600er-Fenster. Der Kopf endet deshalb an der ersten Rumpf-Marke (`Beratungsverlauf:`, `Beschluss:`, `Abstimmungsergebnis:` …), spätestens am Fenster. Die Marke kann nur KÜRZEN, nie verlängern. Die Alternative „ein Abschnitt gehört der Vorlage, deren Nummer zuerst steht" ist verworfen: sie zerschlägt Sammel-Überschriften („TOP 3.4 Tischvorlage Empfehlungen an den Verwaltungsausschuss …"), die mehrere Vorlagen nebeneinander führen und wirklich zu allen gehören.
4. **Der Zu-Dialekt kommt auch KLEINGESCHRIEBEN** („zu 7.1.3 <Betreff> <Nummer>", etwa in Bohmte, Bad Rothenfelde und Hilter). Die Marke braucht **zwei Schranken**, weil im Deutschen jedes Substantiv groß ist und „bis zu N <Einheit>" die häufigste Zahlangabe im Protokoll ist („Verfügungsrahmen bis zu 30.000 Euro"): kein Präpositionswort davor (`bis`, `von`, `mit 4 zu 3 Stimmen`), kein Einheitswort dahinter (`Euro`, `Prozent`, `Jahren`, `Punkte`). Und die Kleinschreibung ist ein EIGENER Dialekt, kein Zusatz zum großen „Zu", sonst schnitten die Geldbeträge mit, statt gegen die echten Überschriften zu verlieren. Das richtige Maß ist die Abstimmungszeile: ein Geister-Abschnitt ohne Vorlagennummer wird nie zugeordnet, der Schaden liegt im ECHTEN Abschnitt, dem das Ende fehlt.
5. **„TOP 5:" mit Doppelpunkt gehört zum TOP-Dialekt.** SessionNet PHP im Amt Itzehoe-Land schreibt „TOP 5: Jahresabschluss … Vorlage: <Nummer>"; ohne die Form ergaben dort viele Protokolle null Abschnitte. Hinter „zu" bleibt die Doppelpunkt-Form ein Verweis („Beschluss 1 zu TOP 11:"): als Marke gelesen schnitte sie den Abschnitt vor dem Abstimmungsergebnis ab.
6. **„Zu N." ist ein eigener Dialekt** (`_ZU_PUNKT_MARKE`), nur als fortlaufende Kette: manche ALLRIS-net-Protokolle gliedern den Protokollteil mit „Zu 3. <Betreff>", die Tagesordnung davor mit „TOP N". Vor dem ersten Glied steht die Tagesordnung: dort stimmt kein anderer Dialekt mit ab. Zwei Ausnahmen: „Abstimmungsergebnis: Zu 1. Mehrheitlich …" ist die Liste der Einzelabstimmungen (eine Marke mit Ergebnis direkt dahinter zählt nicht), und steht vor der Kette schon ein Ergebnis, ist das davor Protokoll.
7. **Der Betreff als Anker** (`vorlagen_ueber_betreff`), nur als Lückenfüller, wenn die Vorlagennummer nur in der (beim Extrahieren in Spalten zerfallenen) Tagesordnung steht: Kandidaten sind die Vorlagen, deren Beratungsfolge genau diese Sitzung nennt (Gremium und Datum); der Abschnitt trägt keine Vorlagennummer im Kopf; der Betreff beginnt als ganze Wörter direkt hinter der Marke, nicht in Klammern oder Anführungszeichen; vor der Marke steht kein Verweis-Wort („den TOP 9", „und TOP 18"), und die Zeile geht nicht mit „und" in die nächste Marke über; mehrdeutig in beide Richtungen heißt kein Treffer. Die Fundstelle trägt `zuordnung: "betreff"` und wiegt weniger als jede Nummer (`_rang`): ein später eintreffender Protokollauszug verdrängt sie.

**Jede Änderung an Marken oder Zuordnung braucht eine Simulation über alle Protokolltexte** (alter gegen neuen Stand, voller `aktualisiere_index(rebuild=True)`, Fundstellen mit Ergebnis je Slug, verloren je Slug), nicht nur Stichproben; danach `build_summaries.py --rebuild-protokolle`, sonst bleiben die schon als `gescannt` vermerkten Protokolle unausgewertet. Die Kennzahl „Auszug enthält den eigenen Betreff" taugt für Fehlzuordnungen NICHT: eine Beschlussvorlage und ihr Änderungsantrag tragen denselben Betreff.

`aktualisiere_index` zerlegt jedes Protokoll nur EINMAL statt je Kandidat.

**Der Rebuild muss AUFRÄUMEN, nicht nur ergänzen** (`_vergessen`). `aktualisiere_index(rebuild=True)` leert nicht nur `gescannt`: der Lauf verwirft vor dem Auswerten alle Fundstellen GENAU DIESES Dokuments, über alle Vorlagen hinweg. Sonst überlebte ein alter, falsch geschnittener Auszug, für den die reparierte Segmentierung gar nichts mehr findet, samt seinem `ergebnis: True` und damit samt Urteil im Filter. Das ist kein Bruch der Additiv-Regel: weggeworfen wird nur, was aus dem Dokument stammt, das im selben Atemzug neu ausgewertet wird. Ein leeres Sidecar (Bild-Scan vor dem OCR) räumt nichts weg, sonst verlöre die Vorlage ihren gültigen Auszug, und weil der Scan nicht als `gescannt` gilt, wäre der Verlust dauerhaft. Nebenwirkung: ein Alteintrag ohne `quelle` zählt in `_rang` als Vollprotokoll; nach einem vollen Rebuild trägt jede Fundstelle ihre `quelle`.

### Kommune und Datum stehen vor dem Volltext, auf allen Wegen
`summary_prompt.kopf_fuer` (Zwilling `frontend/lib/summary-input.vorlagenKopf`, beide über `build_input`/`buildSummaryInput` vor dem Rahmen, wie bei der Einladung) setzt eine Kopfzeile mit Kommune und Datum vor den Volltext. Anlass: manche Vorlagen nennen ihre Gemeinde nirgends, und das Modell schreibt dann „Stadtverwaltung". Der bloße Ortsname reicht dafür nicht: erst „Gemeinde X" trägt die Zuordnungsregel der Prompts (Gemeinde → Gemeindeverwaltung). Führt der Index eine Kommune nur mit dem Ortsnamen, ergänzt die Karte `summary_prompt.KOMMUNEN_AMTLICH` die Körperschaft (an den Vorlagentexten gegenprüfen) und reist im Prompt-Artefakt als `kommunen_amtlich` zum Frontend. Für die ab Werk eingetragenen Kommunen nennt der Index die Körperschaft schon, die Karte ist leer. Python und TS bauen zeichengleiche Kopfzeilen. Wirkt für neu erzeugte Zusammenfassungen; der Bestand bleibt, wie er ist.

**„Neu erstellen“ für Arten ohne Prompt.** `lib/summary-ui.neuErstellbar` blendet den Knopf für eine Vorlagenart aus, die im Artefakt fehlt, und die Route antwortet dort mit `code: "kein_prompt"`, den die Ansicht als dauerhaft behandelt (keine Fehler-Mail). Der Heute-Feed reicht dafür die Vorlagenart durch.

**`build_summaries.ZUSAMMENFASSUNG_AB_ART`** trägt für die Sammel- und Berichtsarten einen Stichtag. Solange diese Arten keinen Prompt haben, ist er wirkungslos; bekommen sie einen, verhindert er, dass der stündliche Lauf den Altbestand still nachholt.

Tests: `test_summaries_einbau_bremse.py`, `test_summary_prompt.py`, `test_summary_gebiete.py` (Kopplung über `summary_prompt.REGISTRIES`), `frontend/lib/summary-ui.test.ts`, `frontend/lib/heute.test.ts`.

### Fremde Schrift wird verworfen

Modelle geben gelegentlich ein Wort in fremder Schrift zurück (Kyrillisch, Arabisch, Persisch). `openai_summary._parse_response` und sein Zwilling `frontend/lib/openai-summary.parseChatCompletion` werfen dann `OpenAIError`: der stündliche Lauf speichert nichts und versucht es beim nächsten Mal, „Neu erstellen“ zeigt „bitte erneut versuchen“. Griechisch bleibt erlaubt (µ, Formelzeichen).

**Nicht rückwirkend**: der Bestand bleibt auf seiner Fassung.

Tests: `test_openai_summary.py` und `frontend/lib/openai-summary.test.ts`.

### Modellwahl: `gpt-6-luna` mit `reasoning_effort=medium`
Kurzzusammenfassungen und Sitzungsvorschau laufen auf `gpt-6-luna`/`medium` (`openai_summary.DEFAULT_MODEL`/`DEFAULT_REASONING_EFFORT`, Frontend-Fallbacks in `lib/summary-prompt-artifact.ts` und `lib/sitzungs-prompt-artifact.ts`). Am Job ist keine Modell-Env gesetzt, es gelten die Code-Defaults; „Neu erstellen“ erhält Modell und Denk-Tiefe über die Prompt-Artefakte. Das Entitäten-Register und der Beschluss-Status haben eigene Paare in `llm.STELLEN` (s. unten).

**Gemessen:** 26 Vorlagen aus vielen Kommunen, alle Prompt-Arten plus zwei lange (28k und 82k Zeichen), exakt der Produktions-Input. Je Modell ein Lauf, dann blinde Faktenprüfung durch fünf Prüfer (vier anonymisierte Fassungen je Vorlage, Volltext daneben). Preise je 1M Tokens Input/Output: mini 0,75/4,50 $, Luna 0,10/0,50 $, Sol 2/10 $.

| Modell | schwere Fehler | leichte | Nutzen 1–5 | Ø Rang | ct/Zsf. (ohne Cache) | Sekunden |
|---|---|---|---|---|---|---|
| `gpt-5.4-mini` low (bisher) | 13, in 9 Vorlagen | 105 | 2,38 | 3,62 | 0,50 | 2 |
| `gpt-6-luna` low | 2, in 2 | 85 | 3,46 | 2,46 | 0,07 | 4 |
| **`gpt-6-luna` medium** | **1, in 1** | 74 | 3,50 | 2,00 | **0,10** | 11 |
| `gpt-6-sol` low | 1, in 1 | 63 | 3,69 | 1,92 | 1,19 | 3 |

mini machte genau die Fehler, die einer Redakteurin schaden: eine Heilung, die die Vorlage ausschließt, eine erfundene Gebührenerhöhung, ein abgelehnter Bebauungsplan, wo nur eine Änderungsanregung abgelehnt wurde, eine Empfehlung, wo der Ausschuss ohne Empfehlung weiterleitete.

**Warum Luna und nicht Sol:** Sol liegt nur knapp vor Luna medium, kostet aber das Elffache. **Warum `medium`:** senkt gegenüber `low` die schweren Fehler von 2 auf 1 und bringt den Rang von 2,46 auf 2,00; der Preis ist die Wartezeit von rund 11 Sekunden bei „Neu erstellen“. Stört sie, ist `OPENAI_REASONING_EFFORT=low` am Job der Rückweg ohne Code; `OPENAI_MODEL=gpt-5.4-mini` stellt das alte Modell wieder her.

**Nicht rückwirkend.** Das Feld `model` je Eintrag zeigt, welches Modell schrieb; `prompt_version` ändert sich bei einem Modellwechsel nicht.

### Beschluss-Status und Entitäten auf `gpt-6-luna`
Beide Pässe laufen auf `gpt-6-luna` mit `reasoning_effort=medium`. Das Paar je Stelle steht allein in `llm.STELLEN`, überschreibbar per `OPENAI_MODEL_BESCHLUSS`/`OPENAI_EFFORT_BESCHLUSS` bzw. `OPENAI_MODEL_ENTITAETEN`/`OPENAI_EFFORT_ENTITAETEN`. Die Entitäten hängen damit nicht an `OPENAI_MODEL` der Kurzzusammenfassungen, der Beschluss-Status nicht am Urteils-Modell des Themen-Abos (`llm.modell_urteil`).

**Beschluss-Status, gemessen:** 147 echte Fälle aus vielen Kommunen, schwierige überproportional (vertagt, zurückgezogen, verwiesen, Kenntnisnahme, mehrere Abstimmungen, gedeckelte Auszüge), exakt der Produktionspfad (`klassifiziere` samt `pruefe_antwort`), je Variante drei Läufe. Wahrheit: 91 einstimmige Fälle, die 56 Streitfälle entschieden zwei blinde Prüfer.

| Variante | falsche Ergebnisse (von 441) | Ausfälle (`unklar` trotz Ergebnis) | instabile Fälle (von 147) | Kosten je Fall |
|---|---|---|---|---|
| nano low (bisher) | 29, in 16 Fällen | 26 | 32 | 0,048 ct |
| luna low | 3, in 3 | 0 | 6 | 0,024 ct |
| **luna medium** | **2, in 2** | **0** | **5** | **0,027 ct** |
| luna none | 15, in 6 | 2 | 6 | 0,020 ct |
| mini low | 13, in 7 | 4 | 13 | 0,191 ct |

nano machte aus „ohne Empfehlung weitergereicht“ ein „angenommen“; die meisten seiner Ausfälle waren Belege, die nicht wörtlich im Auszug standen. low und medium liegen im Rauschen, medium ist der stabilere Wert. Die Stichprobe ist auf schwierige Fälle gewichtet, die absoluten Quoten gelten also nicht für den Bestand. Kosten spielen keine Rolle (im ruhigen Betrieb Cent-Beträge im Monat). Die Messung lief mit einer längeren Fassung des Prompts; für den Prompt in diesem Stand ist sie nicht wiederholt.

**Entitäten, gemessen:** 30 Dokumente aus vielen Kommunen (Anträge, Beschlussvorlagen bis 96k Zeichen, Anlagen, Protokolle, OCR-Texte), exakter Produktions-Input, je Variante drei Läufe; fünf blinde Prüfer bewerteten je Dokument alle vier anonymisierten Ausgaben nebeneinander.

| Variante | schwere Fehler | leichte | übersehene | Nutzwert 1–5 | Platz 1 (von 30) | ct/Dok. |
|---|---|---|---|---|---|---|
| mini low (bisher) | 8 | 55 | 36 | 3,6 | 3 | 0,63 |
| luna low | 5 | 46 | 24 | 3,8 | 4 | 0,07 |
| **luna medium** | **2** | **29** | **16** | **4,4** | **18** | **0,11** |
| luna none | 11 | 73 | 36 | 3,5 | 5 | 0,06 |

luna medium lag in 22 von 30 Dokumenten vor mini (Vorzeichentest p ≈ 0,016); low und none waren gegen mini nur Gleichstand. mini übernahm gelegentlich die Beispiele des Prompts als Entitäten; Luna tat das in 270 Aufrufen nie. Der Kostenbericht von `build_entities` rechnet mit dem Preis des tatsächlich benutzten Modells (`llm.PREISE_JE_M`).
