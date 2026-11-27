# Überwachung: Deadman, Wächter, Alarm-Mails

Warum die Alarmierung so gebaut ist. Alle Zahlen sind Messwerte des jeweils genannten Datums.

## Zielverhalten (Soll, Stand 2026-07-03)

So SOLL das Gesamtsystem laufen (Maßstab für „ist das korrekt gebaut?"):
1. **Tagsüber stündlich** alle Quellen prüfen auf (a) **neue** Vorlagen/Dokumente und (b) **spät hochgeladene alte Protokolle** (erscheinen Wochen–Monate nach der Sitzung).
2. Neu erfasste Bild-Scans **bei Bedarf stündlich OCR-en**.
3. Alles Erfasste — **inkl. Protokolle** — soll **im Volltext durchsuchbar** sein (auch das 12-Monats-Archiv, mittelfristig 12 Jahre).
4. **Bei allen Fehlern eine Mail**; bzw. wenn ein stündlicher Lauf **~6× hintereinander fehlschlägt**, eine Healthcheck-Mail (healthchecks.io, Grace 6h).

## Bekannte Ist-Abweichungen vom Soll (Stand 2026-07-03)

### GELÖST (2026-07-06) — Protokolle jetzt im Volltext

`build_fulltext_db` enumeriert zusätzlich die Sitzungs-PDFs aus dem Bucket (`_session_candidates`), reichert sie aus dem neuen `data/sitzungen.json` (`s3sitzungen.py`, in beiden Protokoll-Pässen von `scrape_incremental` gepflegt) um Gremium/Datum an und legt Sidecars unter `<slug>/text/sitzung__…` an; FTS-Spalten `gremium/sitzungsdatum/sitzung_id`, Frontend rendert eigene Sitzungs-Karten.
Künftige Protokolle laufen automatisch mit; gescannte werden über `ocr_backfill._session_text_key_to_url` OCR-t. **Rollout-Rest:** einmaliger Backfill-Lauf (weites Fenster → `sitzungen.json` + `--rebuild --all`) und Such-Service-Redeploy (neue Spalten) nötig, damit es live greift.
*(Historisch: der FTS-Index wurde nur aus `explorer.json` gebaut, `_iter_docs` sah 0 Sitzungs-URLs.)*

### Fehler-Domänen je Pass (seit 2026-07-06)

Vorlagen- und Protokoll-Pass lagen anfangs im **selben `try`**: Ein Wurf im Vorlagen-Pass übersprang den Protokoll-Pass, und der fiel still aus. Seitdem laufen die Pässe je Kommune in getrennten Fehler-Domänen (`_run_passes`, `test_incremental_pass_isolation.py`), der Deadman-Ping kommt nur bei `all_ok`.

### GELÖST (2026-07-09) — OCR-Job jetzt mit Deadman

`ocr_backfill.py` pingt healthchecks.io am Ende eines gesunden Laufs (`hc.ping_success("ocr")`, Check `ratsmonitor – OCR`, `30 8-18 * * *`, Grace 6 h). Reine Entscheidungsfunktion `_run_healthy(n_pending, counts)` (Tests `test_ocr_deadman.py`): ruhiger Lauf **und** Lauf mit ≥1 Document-AI-Antwort = gesund → Ping; Arbeit vorhanden, aber **keine einzige** Antwort (systematischer Doc-AI-Ausfall) → kein Ping → Alarm nach Grace.
KEIN `/fail`-Ping (6h-Semantik wie beim Scraper), eigene Failure-Domain (`HC_PING_OCR`, unabhängig vom Scraper). Ein einzelner OCR-Fehler pro PDF alarmiert bewusst nicht.
*(Weiterhin kein `RESEND_API_KEY` am OCR-Job — bewusst; der Deadman ersetzt die fehlende Direkt-Mail.)*

**Fehler-Quarantäne (2026-09-23):** Vier PDFs, die Document AI jede Stunde mit `InvalidArgument` ablehnte, hielten den Ping vier Wochen an (26 Fehlalarme, Log `KEIN Deadman-Ping … {'ocr_error': 4}`). Jetzt: ein Key mit 3 dokument-spezifischen Fehlschlägen in Folge kommt in `data/ocr-errors.json` in Quarantäne, zählt nicht mehr für `_run_healthy` und wird nur wöchentlich erneut versucht. Log-Zeilen `[ocr] Quarantäne (N Dokumente …): [keys]` und `NEU in Quarantäne: …`. Schutz gegen das Maskieren eines echten Ausfalls, drei Riegel: (1) nur `InvalidArgument` zählt, nie Unavailable/PermissionDenied/Quota/Timeout, `download_failed` oder `kein_url_mapping`; (2) nur mit Lebenszeichen im selben Lauf: ein echtes Dokument bekam eine Antwort, oder ein **Kanarien-PDF** (eine Seite „Ratsmonitor Lebenszeichen", selber Pfad `docai_ocr.ocr_pdf`) kam mit Text zurück; (3) mehr als 10 frische Ablehnungen in einem Lauf zählen gar nicht. Randfall „alles Offene steht in Quarantäne" (seit 2026-09-24 ebenso „alles Offene war über 40 MB", `zu_gross`, und „mindestens fünf `blank` ohne einen einzigen Text", `ALLE_BLANK_AB`, falls `document.text` systematisch leer käme; antwortet die Kanarie dann nicht mit Text, zählen diese Blanks auch nicht für `ocr-blank.json`): der Lauf pingt nur, wenn das Kanarien-PDF antwortet (kostet eine Seite je Lauf, ca. 330 Seiten bzw. 0,50 $ im Monat, solange Quarantäne-Dokumente offen sind). Log-Zeilen `[ocr] Kanarien-PDF: …`. Tests `test_ocr_quarantaene.py`. **Restrisiko:** ein Fehler, der nur eine bestimmte PDF-Sorte (z. B. mehrseitige Chunk-Aufrufe) als `InvalidArgument` ablehnt, während die Kanarie durchkommt, würde bis zu 10 Dokumente je Lauf nach drei Läufen still quarantänieren; die Log-Zeile `NEU in Quarantäne` ist dann die Spur.

### „Mail bei allen Fehlern" nur teilweise

Nur Gate-Fehler mailen sofort (`notify_captcha`, mit Grace); ein robots.txt-Verbot macht die Kommune rot (`RobotsVerboten`, Zeile `[robots] VERBOTEN` im Log); `total_err` (Kommune-/Index-Fehler) wird nur geloggt, `main()` endet mit 0.

### GELÖST (2026-07-09) — Späte OParl-Protokolle alarmieren jetzt

Alarm-Anker ist der *Fund-Übergang auf einer bereits verfolgten Sitzung* — ein Doktyp, der im persistierten Worklist-Stand (`entry["found"]`) fehlte und jetzt da ist (`pending_protocols.alerts_due`), nicht mehr die Sitzungstermin-Aktualität (60d). Damit melden auch Protokolle, die Monate nach der Sitzung über die Worklist nachgepollt werden.
**Erstsichtung alarmiert NIE** (Sitzung noch nicht in der Worklist): backfill-sicher (leere Worklist = alles Erstsichtung) UND re-alarm-sicher (eine per `reconcile` aufgelöste Sitzung fällt aus der Worklist → wird wieder zur Erstsichtung → würde sonst stündlich neu alarmieren, solange der Sitzungstermin jung ist — genau dieser Bug wurde im Prod-Testlauf gefunden). Backfill ist damit ohnehin still; `ALERT_SUPPRESS=1` schaltet zusätzlich hart ab (s. [runbook.md](runbook.md), Archiv-Backfill; seit 2026-07-10 dauerhaft am Job gesetzt und am Chokepoint `_fire_stage_alerts` für ALLE Pfade wirksam — s. „Zwei-Stufen-Protokoll-Alarm" weiter unten). *(Historisch: `fresh = new_found - prev_found` war per `_recent(sitzungsdatum, 60d)` gegated → Worklist-Nachzügler außerhalb 60d wurden nie gemailt.)*

## Deadman-Switch und stille Ausfälle

### `_fail_if_gate_blocked` (`scrape_incremental`)

Ein Lauf, dessen Adapter die Gate-Ausnahme geschluckt hat, gibt 0 Treffer OHNE Exception → ohne diese Prüfung feuert der Deadman-Erfolgs-Ping trotzdem (so ist es 2026-06 einmal wochenlang still passiert). Wir werfen, damit der Erfolgs-Ping ausbleibt.

### `robots_txt.pruefen` (`scrape_incremental`, Kalender-, Personen- und Beratungsfolge-Job)

Dieselbe Lücke gibt es beim robots.txt-Verbot: Ein Adapter, der einen verbotenen Nebenweg (Anlage, Personen-Detail) still überspringt, lieferte sonst einen Teilbestand mit grünem Ping. `robots_txt` merkt sich jeden Treffer; vor jeder Kommune `vergessen()`, danach `pruefen(stadt)`, das bei einem Treffer `RobotsVerboten` wirft. Ein verbotenes Portal fällt im Retry-Pass nicht erneut an, weil das Verbot kein transienter Fehler ist.

### Kein `/fail`-Ping beim Deadman-Switch

Er würde sofort alarmieren und die 6h-Toleranz aushebeln. Die 6h ergeben sich allein aus der Grace-Time (`0 8-18 * * *` + 6h Grace); ein Erfolg in 6h genügt.

**Die eine Ausnahme ist der Kalttest** (`kalttest.py`, seit 2026-09-24). Er läuft einmal am Tag, eine Toleranz über mehrere Läufe gibt es nicht, und ein gerissenes Budget heilt nicht von selbst: es bleibt, bis jemand die Ursache behebt. Deshalb meldet er sofort:

- **Budget gerissen** → `/fail` mit den Zeilen `key ist=… budget=…`, Exit 0 (der Lauf selbst war in Ordnung).
- **Nicht messbar** (401/Umleitung, 5xx, Timeout, Funktion nicht in `fra1`, weniger als `mindestens_unbesucht` kalte Vorlagen) → `/fail` mit Grund und Exit 1. Das ist sein Leer-Signal: ein Lauf, der nichts messen konnte, ist kein grüner Lauf.
- Sonst Erfolgs-Ping mit allen Zeilen im Rumpf (im Ereignis-Log des Checks nachlesbar).

Budgets und Referenzwerte: `frontend/perf-budgets.json`; der Weg zur Ursache: Skill `kaltstart-messen`.

### Retry-Pass am Laufende (`_retry_failed`, seit 2026-08-05)

Die Pass-Fehler des stündlichen Laufs sind fast durchweg transient (Read-Timeout, SSL-Reset, sporadische 403) — tagsüber heilt sie der nächste Stundenlauf stumm.
Im **letzten Lauf des Tages** (18 Uhr, Scheduler `0 8-18`) gibt es dieses „nächste Mal" nicht mehr: die 6h-Grace läuft in die Nachtlücke, der Check kippt um Mitternacht und mailt einen Fehlalarm für eine längst wieder gesunde Kommune (die typische Ursache: ein einziger fehlgeschlagener 18-Uhr-Lauf). Deshalb bekommt jede gescheiterte Kommune im selben Lauf einen zweiten Anlauf, bevor der Erfolgs-Ping endgültig ausbleibt.
Wiederholt werden **nur die gescheiterten Pässe** (`_run_passes(..., failed_out=…)`), nicht ihre gesunden Geschwister; der Ping feuert weiterhin nur bei `all_ok`, der Deadman bleibt also gleich streng.
Drei Schutzschalter, damit der Retry nie schlimmer ist als das Problem: `RETRY_MAX_CITIES` (>8 gescheiterte Kommunen = echter Ausfall, kein Retry — dann *soll* alarmiert werden), `RETRY_MAX_RUNTIME_SEC` (Lauf schon >600s = kein Retry, sonst drohte das harte Job-Timeout (heute 3000 s, `RETRY_MAX_RUNTIME_SEC=1800` am Job) und damit der Ausfall der nachgelagerten Volltext-/Summaries-Pings) und `RETRY_DELAY_SEC` (45s Pause). Der Retry läuft **vor** `_reset_captcha_streaks` und `s3index.merge_new` (sein Ertrag gehört noch in den Index); Retry-Fehler landen bewusst **nicht** erneut in `total_err`. Tests: `test_incremental_retry.py`.

### Leer-Signal der Sitzungsvorschau (`build_sitzungs_summaries.lauf_gesund`, seit 2026-09-16)
Deadman `HC_PING_SITZUNGS_SUMMARIES` (Check `ratsmonitor – Sitzungsvorschau`, `0 8-18 * * *`, Grace 6 h, kein Fail-Ping). Der Erfolgs-Ping feuert nur, wenn `vstats["errors"] == 0` **und** `lauf_gesund` zustimmt. Zwei Urteile stecken darin, beide nicht offensichtlich:

- **Nichts zu tun ist gesund.** Leerphasen sind hier der Normalfall — an einem Montag ohne neue Einladung passiert schlicht nichts. Ein versuchter Lauf ohne eine einzige Antwort ist dagegen krank, denn genau so sieht „beide OpenAI-Keys tot" aus; das fängt der `errors`-Zweig.
- **Ein ABGESCHALTETER Pass meldet keine Gesundheit** (`stats["aus"]` → `False`). Fällt `SITZUNGS_SUMMARY_FENSTER_TAGE` weg (vergessene Env, frisch deployter Job), stünde der Pass sonst still und der Check bliebe grün — exakt die Defektform, die er fangen soll. Wer ihn bewusst abschaltet, **pausiert den Check**; ein gefälschter Ping wäre die falsche Antwort.

Die `total_err.append`-Zeilen in diesem Block sind wie bei allen späten Pässen tot (s.u.), hier aber folgenlos: der Pass schweigt nicht, weil die Liste gelesen würde, sondern weil der Erfolgs-Ping ausbleibt.

### Leer-Signal der komprimierten Such-Kopie (`build_fulltext_db.kopie_gesund`, seit 2026-09-24)
Die Erfolgs-Pings des stündlichen Volltext-Appends (`HC_PING_FULLTEXT_INDEX`, Nachlauf) und des Nacht-Neubaus (`HC_PING_FULLTEXT_REBUILD`) feuern nur, wenn das Manifest eine komprimierte Kopie genau der aktuellen DB nennt (`db_zst` = `<db>.zst`, `db_size` > 0). Scheitert der zstd-Upload, läuft der Pass sonst sauber durch, und der Such-Dienst lädt beim Kaltstart still die volle DB: ~20 statt ~5 s, ohne Fehler (docs/infra.md, Such-Service). Kein eigener Check, bewusst: der ausbleibende Ping des bestehenden Checks ist das Signal, die Ursache steht im Job-Log (`KEIN Erfolgs-Ping: Manifest ohne passende zstd-Kopie` bzw. im Nachlauf als Pass-Fehler). Nicht abgedeckt ist eine hochgeladene, aber beim Entpacken kaputte Kopie; die meldet nur das Log des Such-Dienstes (`komprimierte Kopie untauglich`). Bewusst ohne Log-Alarm: zstd trägt eine eigene Prüfsumme, und der realistische Fehler ist der gescheiterte Upload.

### Beschluss-Status: der Ping war bis 2026-09-16 ein No-op
Deadman `HC_PING_BESCHLUSS_STATUS` (Check `ratsmonitor – Beschluss-Status`, `0 8-18 * * *` Europe/Berlin, Grace 6 h). Erfolgs-Ping nur, wenn kein Urteil am Modell scheiterte (`bstats["errors"] == 0`), Semantik wie beim Summaries-Nachbarn.

**Der Fall, der hierher gehört, ist die Zeit davor.** `hc.ping_success("beschluss_status")` stand seit dem Einbau des Passes im Code, die Env-Var am Job fehlte — und ohne sie überspringt `hc.ping_success` den Ping **still**. Der Pass sah im Code also überwacht aus und war es nicht: er hätte dauerhaft ausfallen können, ohne dass irgendwo etwas aufleuchtet, und seine Urteile speisen den Explorer-Filter „Beschluss-Status". Wer einen neuen Ping einbaut, ist damit erst fertig, wenn die Var am Job steht; der Code allein belegt nichts.

**Kein `lauf_gesund` wie bei Markup und Sitzungsvorschau, und das ist Absicht.** Die beiden brauchen eines, weil sie einen Aus-Zustand kennen, in dem sie nichts tun und trotzdem fehlerfrei zurückkehren. Dieser Pass hat keinen: `backend="openai"` steht hart im Aufrufer, und `BESCHLUSS_MAX_PRO_LAUF` deckelt nur, schaltet nicht ab. Ein `unklar` ist ausdrücklich kein Fehler (der Auszug trug kein lesbares Ergebnis) und wird gespeichert, statt Stunde um Stunde neu bezahlt zu werden.

### Leer-Signal des Markup-Passes (`build_markup.lauf_gesund`, seit 2026-09-16)
Der Markup-Pass hat einen eigenen Deadman (`HC_PING_MARKUP`, Check `ratsmonitor – Markup`, `0 8-18 * * *`, Grace 6 h), und der ist das **einzige** Signal, das ihn verlässt. Grund: `total_err` wird in `scrape_incremental` zuletzt beim „Fertig:"-Block gelesen; alles, was die fünf späten Pässe danach anhängen (Fulltext, Markup, Summaries, Beschluss-Status, Sitzungsvorschau), liest niemand mehr. Für die vier Nachbarn ist das folgenlos, weil sie inzwischen alle einen Deadman haben (`build_beschluss_status` seit dem 16.09.2026, s.o.) — für den Markup-Pass wäre ein `total_err.append` eine Meldung ins Nichts gewesen. Ein Test hält das fest (`test_incremental_pass_isolation`).

Der Ping feuert nur, wenn `lauf_gesund` zustimmt, und das ist bewusst mehr als „nicht abgestürzt": **≥20 geschriebene Sidecars und NULL Auszeichnungen** gelten als Defekt. Fettung tragen gemessen 99 % der Vorlagen; liefert der Extraktor nach einem PyMuPDF-Update zwar Text, aber nie mehr eine Marke, sähe jeder Lauf gesund aus und die Zusammenfassungen würden Stück für Stück schlechter, ohne dass irgendwo etwas geworfen wird. Genau dafür ist die Schwelle da. Unter 20 geschriebenen Sidecars gilt ein marken-loser Lauf als gesund: drei Bild-Scans hintereinander sind Alltag.

Ein schlichter Absturz des Passes ist dagegen harmlos und kein Alarm wert — dann entsteht die Zusammenfassung aus dem Klartext-Sidecar, also exakt wie vor dem Feature.

### Leer-Signal der Wortmeldungen und Inhaltsauszüge im Abo-Lauf (`abo_lauf.lauf`, seit 2026-09-25)
Die Personen-Abo-Mails zeigen je Fund, was die Person gesagt hat (`abo_wortmeldung`, OpenAI). Scheitert das Modell, geht der Fund trotzdem raus, mit dem Suchausschnitt wie vor dem Feature. Genau deshalb fiele ein totes Backend (falscher Key, fehlendes `ABO_LLM`, geändertes Schema) niemandem auf: die Mails kämen weiter, nur eben ohne Zusammenfassung. Scheitern in einem Lauf **alle** geprüften Aufrufe, bucht `lauf` deshalb `("lauf", "alle N Wortmeldungs-Aufrufe gescheitert")`, und der Deadman „Abo-Zustellung" schweigt. Ein einzelner Fehlschlag unter mehreren ist kein Alarm. Nicht gezählt werden Funde ohne Volltext (OCR steht aus) und Funde hinter dem Deckel oder Zeitbudget: das ist kein Ausfall des Modells.
Dasselbe Signal hat der Inhaltsauszug der Themen-Abos (`abo_inhalt`, seit 2026-09-25): scheitern alle Aufrufe eines Laufs, bucht `lauf` `("lauf", "alle N Inhalts-Aufrufe gescheitert")`; die Mails gehen mit der Begründung des Urteils raus.

### Leer-Signal und Deadman der Gremien-Abos (`abo_gremien_lauf`, live seit 2026-10-07)
Der Lauf erkennt Neues per Diff gegen den Index. Ein leerer oder halber Index wirft nichts und sähe wie ein ruhiger Tag aus; schlimmer, ein Diff gegen nichts striche den Zustand. Deshalb gilt eine Quelle mit **0 Sitzungen oder 0 Vorlagen** als Defekt: der Lauf bearbeitet und schreibt nichts, bucht `("quelle", …)`, und der Deadman `HC_PING_GREMIEN_ABOS` (Slug `gremien_abos`, Cron `35 6,8-18 * * *` Europe/Berlin, Grace 13 h, nur Erfolgs-Ping; 13 h überbrücken die Nachtlücke 18:35 bis 6:35, ein einzelner gescheiterter Lauf alarmiert nicht) schweigt. Ebenso bei einem abgelehnten Versand oder einem nicht schreibbaren Zustand. Der Kill-Switch `GREMIEN_ABO_SUPPRESS=1` ist kein Fehler (der Ping kommt weiter). Details: `docs/gremien-abo.md`.

### Leer-Signal und Deadman des Storyalarm-Abos (`storyalarm_abo_lauf`, Job `ratsmonitor-storyalarm-lauf` seit 2026-10-12)
Der Lauf liest je abgedecktem Slug `storyalarm/index/<slug>.json` aus dem privaten Bucket. Ein Index, der sich nicht lesen lässt (Rechte, Netz), fehlt oder **keinen einzigen Fund** trägt, ist ein Defekt: der Lauf verschickt und vermerkt nichts, bucht `("index", …)`, und der Deadman `HC_PING_STORYALARM_ABOS` (Check „ratsmonitor – Storyalarm-Abos“, Slug `storyalarm_abos`, Cron `0 6-20 * * *` Europe/Berlin, Grace 11 h über die Nachtlücke 20 bis 6 Uhr, nur Erfolgs-Ping) schweigt. Ebenso bei abgelehntem Versand oder nicht schreibbarem Vermerk. Ein Lauf ohne neue Funde ist gesund. Kill-Switch `STORYALARM_ABO_SUPPRESS=1` ist kein Fehler. Details: `docs/storyalarm.md` § Abo.

## Leerlauf-Wächter

### Leerlauf-Wächter: der Deadman kennt nur „geworfen oder nicht" (`leerlauf.py`, seit 2026-08-24)
Der Erfolgs-Ping hängt allein daran, dass ein Pass ohne Exception durchlief (`_run_passes` → `all_ok` → `hc.ping_success`). HTTP-Fehler werfen (alle Adapter rufen `raise_for_status`), eine Gate-/WAF-Seite mit Status 200 fängt `_fail_if_gate_blocked` — aber ein **umgebautes RIS** wirft nichts: der Selektor trifft nicht mehr, der Parser liefert 0 Zeilen, Status 200, Erfolgs-Ping, alles grün, und die Kommune ist seit Wochen blind.
Genau diese Lücke schließt der Wächter.
Fünf Regeln, die man dem Code sonst nicht ansieht:
1. **Beobachtet wird die LISTING-Länge, nicht die Zahl der Neuzugänge.**
   „40 Vorlagen im Fenster, davon 0 neu" ist der gesunde Normalfall (`melle` liefert das wochenlang), „0 Vorlagen im Fenster" ist der Verdachtsfall.
   Ein Wächter auf den Neuzugängen alarmierte in jeder ruhigen Woche.
2. **Die Schwelle kommt aus der eigenen Historie jeder Kommune, nicht aus dem Bauch.**
   `messen()` bestimmt aus `data/explorer.json` je Kommune die längste Phase, in der das 30-Tage-Vorlagenfenster durchgehend leer war; die Schwelle ist der **doppelte** Messwert, mindestens 45 Tage.
   Die längste übliche Pause zwischen zwei neuen Vorlagen reicht je Kommune von null Tagen (Melle) bis zu fast zwei Monaten bei kleinen Gemeinden; eine globale Schwelle läge über 100 Tagen und wäre für große Kommunen wertlos.
   Die Tabelle `MESSUNG_2026_08` neu erzeugen mit `python leerlauf.py --messen` (meldet auch, welche Schwelle zu eng geworden ist und welche neue Kommune reif für die Tabelle ist). **Eine neu eingebaute Kommune braucht dabei nichts**: ein unbekannter Slug läuft auf `SCHWELLE_UNBEKANNT` (150 Tage) und wird erst nach einem vollen Jahr Bestand gemessen (`REIFE_TAGE`) — aus drei Monaten Ausschnitt abgeleitet wäre die Schwelle zu eng.
   Rezept in `docs/runbook.md`.
3. **Über `SCHWELLE_MAX` (150 Tage) wird nicht alarmiert, sondern gar nicht mehr überwacht.**
   Wer regelmäßig fünf Monate schweigt, gibt kein Signal her; ein Fehlalarm wäre schlimmer als die Lücke.
   Bei der Messung fiel keine darunter, die schärfste Schwelle ist 45, die weiteste 108. Neu eingetragene Kommunen laufen bis zu ihrer ersten Messung auf `SCHWELLE_UNBEKANNT`.
4. **Unbeobachtete Kalenderzeit ist keine Stille** (`LUECKE_STUNDEN`, 36 h). Nach einer Job-Pause, einem Backfill oder einem lokalen Teillauf beginnt die Phase neu, statt dass der erste Lauf danach sofort mailt.
   Aus demselben Grund ist der **Kaltstart still**: der erste Prod-Lauf legt `data/leerlauf.json` an und setzt `leer_seit` auf jetzt — die frühestmögliche Mail liegt eine volle Schwelle in der Zukunft, auch für die acht Kommunen, die im Moment (Sommerpause 2026) tatsächlich ein leeres Fenster haben.
5. **Gelernt wird nur aus ÜBERSTANDENEN Leerphasen.**
   Kommt das Listing von allein zurück, war die Stille nachweislich echt → sie hebt die Schwelle dauerhaft (`gelernt`, Faktor 2). Eine noch laufende Phase lernt nichts — sie könnte der Defekt selbst sein.
   Die Schwelle kann dadurch nur weiter werden, nie enger.
Der Wächter meldet per Mail (`notify_captcha._send`, höchstens eine Mail je Kommune und Tag, Tages-Drossel erst **nach** erfolgreichem Versand) und lässt den Deadman bewusst in Ruhe: eine stille Kommune ist kein gescheiterter Lauf, und ein Wurf im Pass würde den Retry-Pass (`RETRY_MAX_CITIES`) mit einem Dauerfehler belegen.
Zustand in `data/leerlauf.json`, ein GCS-Read und ein Write pro Lauf.
**Nicht überwacht ist der Protokoll-Pass:** dort sind die echten Leerphasen um ein Vielfaches länger (kleine Gemeinden haben wenige Sitzungen mit Dokumenten im Jahr), die Schwelle läge jenseits von `SCHWELLE_MAX` und das Signal wäre wertlos.
Tests: `test_leerlauf.py` — darunter ein Replay, das jede Kommune genau so lange schweigen lässt, wie sie es 2025/26 wirklich tat.

## Laufzeit

### Der Deadman misst nicht, wie knapp es war (`laufzeit.py`, seit 2026-09-16)

Der Deadman-Switch kennt genau zwei Zustände: der Lauf hat geworfen oder nicht.
Wie viel Reserve dabei blieb, sieht er nicht — und das ist keine akademische Lücke.
Am 16.09.2026 kam der 10-Uhr-Lauf mit **vier Sekunden** Reserve durch, pingte grün und
sah im Log aus wie jeder gesunde Lauf davor. Eine Stunde später riss derselbe Lauf die
Grenze. Danach passierte zweierlei, und beides leise: die nachgelagerten Pässe fielen
aus, weil sie hinten stehen, und Cloud Run startete wegen `max-retries 1` einen zweiten
kompletten Scrape über alle Portale, also doppelter Traffic auf allen Quellen. Aufgefallen ist die Sache erst, als jemand die
Execution-Liste von Hand las.

Der Wächter misst deshalb am Ende jedes Laufs die Gesamtdauer gegen das Budget und
warnt in zwei Stufen, bei **75 %** und **90 %**, je genau einmal. 75 % ist früh genug,
dass noch ein Viertel Budget zum Handeln bleibt; 90 % ist die letzte Warnung vor der
Kante. Sinkt die Laufzeit wieder unter die unterste Stufe, beginnt die Folge von vorn —
sonst schwiege der Wächter nach einem einmaligen Ausreißer für immer und meldete beim
nächsten Anlauf erst bei 90 %.

**Das Budget muss als Env gesetzt sein, geraten wird nicht.** Cloud Run reicht das
Task-Timeout nicht in den Container durch (nur `CLOUD_RUN_JOB`, `CLOUD_RUN_EXECUTION`,
`CLOUD_RUN_TASK_*`), deshalb trägt der Job **`LAUFZEIT_BUDGET_SEC`** — aktuell `3000`,
passend zu `--task-timeout=3000`. **Wer das Timeout ändert, muss die Var mitziehen**,
sonst wacht der Wächter gegen die falsche Zahl. Fehlt sie ganz, ist er ein No-op und
meldet nichts, statt gegen eine erfundene Grenze zu alarmieren.

Wie seine beiden Geschwister wacht er nur: er wirft nie, rührt den Deadman nicht an und
schluckt auch einen geplatzten GCS-Zugriff. Stand je Lauf in `data/laufzeit-<lauf>.json` (`incremental-a/b/c/d/alle`, `nachlauf`; seit 2026-09-23, vorher ein gemeinsamer Stand, in dem eine ruhige Gruppe die gemeldete Stufe einer knappen zurücksetzte und die dann jede Stunde mailte), Versand über
denselben Weg wie `leerlauf`, ein gescheiterter Versand wird im
nächsten Lauf wiederholt (die Stufe wird erst nach erfolgreicher Mail festgeschrieben).
Stand nachsehen mit `python laufzeit.py` (zeigt alle Läufe aus `laufzeit.LAEUFE`). Tests: `test_laufzeit.py`, darunter ein
Verdrahtungstest, der per `inspect.getsource` sicherstellt, dass der Aufruf nicht still
aus `scrape_incremental.main` verschwindet.

### Zeitbudget je Kommune: ein langsames Portal reißt nicht die Gruppe (`zeitbudget.py`, seit 2026-09-25)

Ein langsames Portal (20 bis 115 s je Seite statt unter einer Sekunde) hielt eine ganze Gruppe auf: sie arbeitet ihre Portale seriell ab und riss das 3000-s-Task-Timeout, keines der Portale dahinter lief oder pingte.

Deshalb hat jede Kommune im **Stundenlauf** (`--gruppe`, `--alle`) eine Frist:
`KOMMUNE_BUDGET_SEC` (Default 900, weit über der langsamsten gesunden Kommune), gedeckelt durch den Rest bis `LAUFZEIT_BUDGET_SEC` abzüglich `LAUF_RESERVE_SEC` (300)
für Merge und Retry. Nach Fristablauf weist ein Wächter an `session.send` (`make_session`)
jeden weiteren Abruf ab, bevor er rausgeht; die Adapter-Schleifen laufen dadurch schnell
leer, ohne die Frist zu kennen. `_run_passes` prüft vor und nach jedem Pass und wertet auch
einen Folgefehler nach Fristablauf („Export nicht erreichbar: ZeitbudgetErreicht…") als Budget.

Folge: Log `[<Stadt>] FEHLER: Zeitbudget erreicht (<n> s) — Kommune abgebrochen, kein
Deadman-Ping, kein Retry`; die bis dahin gesicherten Vorlagen kommen trotzdem in
`explorer.json`, die nächste Kommune läuft mit frischer Frist. **Kein Retry**, weil er dem
langsamen Portal ein zweites Budget schenkte; der nächste Stundenlauf ist der Retry. Bleibt
ein Portal sechs Läufe in Folge zu langsam, alarmiert sein Healthcheck, und das ist gewollt:
Budget anheben oder Portal klären. Jede Kommune loggt `Kommune fertig in <n> s (Budget <m> s)`,
daraus lässt sich die Frist nachstellen. Backfills (`--slug`, `--only-new`) haben kein
Budget. Überlauf: höchstens ein laufender Abruf samt urllib3-Retries. Tests:
`test_zeitbudget.py`, `test_incremental_zeitbudget.py`.


## Alarm-Mails

### Alarm nur bei Fehler / nur für kürzlich freigegebene Docs

Kein Spam, kein Cold-Start-Flood beim Backfill (`ALERT_MAX_AGE_DAYS`).

### Zwei-Stufen-Protokoll-Alarm

Journalistisch zwei Anlässe — Beschlussübersicht („was entschieden", Tage später) vor Vollprotokoll („wie debattiert", Wochen später). **Seit 2026-07-10 dauerhaft stummgeschaltet** (Entscheidung: keine Protokoll-Mails mehr): `ALERT_SUPPRESS=1` liegt fest als Env am `-incremental`-Job, und der Kill-Switch greift jetzt am zentralen Chokepoint `_fire_stage_alerts` (`test_alert_suppress.py`) — vorher deckte er nur den OParl-Pfad ab, der Session-/ALLRIS-/regisafe-Pfad mailte weiter.
Code/Erfassung bleiben intakt; Reaktivierung = Env-Var entfernen.
Gate-/Fehler-Mails sind davon unberührt.

### Protokoll-Erfassung ist quellenabhängig

Late-Publication (Protokolle Wochen bis Monate nach der Sitzung) wird je RIS unterschiedlich gefangen.
**Session** (`do0040`) ist nach *Freigabedatum* sortiert → ein spät veröffentlichtes Protokoll taucht am Release-Tag im 60-Tage-Fenster wieder auf, keine Worklist nötig.
**OParl** listet Meetings nach Termin und die Files tragen kein Freigabedatum → hier greift die **`pending_protocols`-Worklist**: Sitzungen ohne Protokoll werden über das 60-Tage-Fenster hinaus per SILFDNR nachgepollt (`OP.get_meeting`), bis das Protokoll erscheint (`reconcile`→resolve) oder die Sitzung nach 120 Tagen `expire`t.

### `_alert_recency_date` (`scrape_incremental`)

ALLRIS-classic- und regisafe-Sitzungsdokumente tragen **kein Freigabedatum**. Die Alarm-Recency fällt für sie auf das Sitzungsdatum zurück, sonst könnten diese beiden Kommunen strukturell **nie** einen Protokoll-Alarm feuern (`recent_fresh` bliebe immer leer). Der Fallback ist bewusst **adapter-gesteuert** (`SITZUNGSDOK_HAT_FREIGABEDATUM = False` an AL/RG), nicht global: Session setzt `freigabedatum` nur bei vorhandener Detail-Liste, ein globaler Fallback hätte dort still neue Alarm-Mails erzeugt.
Preis der Lösung: Spät-Protokolle (mehr als `ALERT_MAX_AGE_DAYS` nach der Sitzung) alarmieren bei AL/RG nicht; erfasst werden sie trotzdem.

### Leer-Signal des Personen-Jobs (`mitgliedschafts_historie.pruefe_leerlauf`, seit 2026-09-16)
Der Leerlauf-Wächter (`leerlauf.py`) überwacht den **Vorlagen-Pass**; der wöchentliche Personen-Job hatte keinen. Er brauchte auch keinen, solange seine Artefakte überschreibbar waren: eine Leerlieferung machte den Index kaputt, der nächste gesunde Lauf heilte ihn.
Mit `data/mitgliedschafts-historie.json` stimmt das nicht mehr. Das Journal ist **additiv und nicht zurückzunehmen** — ein einmal eingetragenes „vermisst seit" bleibt stehen, und eine Leerlieferung (Status 200 mit null Zeilen: umgebautes RIS, Prüfseite, auf AJAX umgestellte Suche) schriebe eine Massen-Abwahl, die kein späterer Lauf mehr heilt.
`pruefe_leerlauf` meldet deshalb jeden Slug, dessen laufende Zeilen unter `LEER_QUOTE` (Default 0,5, Env `HISTORIE_LEER_QUOTE` am Job) des bekannten Bestands fallen; unter `LEER_MINDESTBESTAND` (10) bekannten Zeilen schweigt er, dort ist „eine weniger" der Normalfall. Ein Treffer hält den **ganzen** Lauf an: kein GCS-Write, kein Ping, Alarm über den Deadman `HC_PING_PERSONEN` nach der Grace-Zeit. Das deckt zugleich eine alte Lücke — dieselbe Leerlieferung riss bisher `gremien.json` und den Personen-Index mit, nur ohne Spur.
Stellt eine Kommune nach einer Wahl legitim wochenlang auf leer, ist `HISTORIE_LEER_QUOTE=0` am Job die Notbremse.
**Seit 2026-09-28 hält ein Treffer nicht mehr den ganzen Lauf an**, s. den folgenden Abschnitt: die verdächtige Kommune gilt als ausgefallen.

### Journal und Räte des Personen-Jobs (`personen-journal.json`, `raete.json`, seit 2026-10-07)
Beide hängen hinter den bestehenden Sicherungen: geschrieben nur, wenn der Lauf schreibt (`entscheide`), nur für gescrapte Kommunen, also nach Leerlauf-Wächter, Ausfall-Rückfall und Abdeckungs-Halt. Ein eigenes Leer-Signal brauchen sie nicht: eine Leerlieferung hält schon der Leerlauf-Wächter auf, und null Ereignisse in einer Woche sind für ein Gebiet ein normaler Zustand (der Lauf steht trotzdem mit `anzahl: 0` in `laeufe`).
Was bleibt, ist der Schreibfehler, und der ist **nicht still**: ein Fehler beim Bauen oder Schreiben (auch ein unlesbares Journal, das bewusst nicht überschrieben wird) hält Index und `gremien.json` nicht auf, macht den Lauf aber nicht „voll erfolgreich": `build_personen_all.run` pingt dann `/fail` mit dem Grund im Text (`person_changes.LETZTER_JOURNAL_FEHLER`, Liste `nachgelagert`). Log: `[person-changes] Journal: …`, `[raete] N Räte …`.

### Ausgefallene Kommune im Personen-Job: letzter Stand und sofortige Mail (seit 2026-09-28)
Der Personen-Index ist ein Voll-Rebuild, deshalb schrieb der Lauf bei JEDER ausgefallenen Kommune nichts (sonst fielen ihre Personen aus dem Live-Index, Vorfall 2026-07-09), und sperrte ein Portal jede Anfrage, schrieb er gar nicht mehr. Entschieden ist: die Kommune behält ihren letzten Stand, der Rest wird aktualisiert, und die Mail kommt **schon im ersten betroffenen Wochenlauf**.
- Eine Kommune gilt als ausgefallen, wenn sie auch im zweiten Versuch am Laufende wirft (`build_personen_all.scrape_alle`) oder der Leerlauf-Wächter sie meldet.
- Hat sie einen Stand, der höchstens `PERSONEN_STAND_MAX_TAGE` (Default 56) alt ist (`data/stammdaten-stand/<slug>.json`, `stammdaten_stand.py`), wird er vor dem Profilbau in die DB geladen. Hat sie live keinen Bestand in `gremien.json`, fehlt sie einfach. Hat sie Bestand, aber keinen frischen Stand, schreibt der Lauf **nichts**, wie früher.
- **Deadman `HC_PING_PERSONEN`: jede Abweichung vom vollen Erfolg ist ein `/fail`-Ping** mit den Kommunen und dem Grund im Text (`entscheide`), also Mail am selben Morgen. Eine Grace-Zeit als Toleranz hieße beim Wochenjob eine Woche Schweigen. Die 6-Stunden-Regel ohne `/fail` aus `healthcheck.py` gilt weiter für den Stundenlauf.
- **Ausnahme Portal-Sperre:** eine gesperrte Kommune (`portal_sperre`), deren letzter Stand gehalten ist oder die live keinen Bestand hat, pingt grün; der Ping-Text nennt sie („Portal gesperrt"). Die Sperre meldet ihr Slug-Deadman, ein zweiter roter Check für dieselbe Ursache wäre Rauschen (bewusste Entscheidung). Blockiert sie den Write, bleibt es `/fail`. Grenze: sperrt ein Portal nur den Stammdaten-Scrape, während der Stundenlauf durchkommt, ist ihr Slug-Check bloß bis zur nächsten Probe rot (dann kommt „Portalsperre aufgehoben"), und der Personen-Check bleibt grün, bis der gehaltene Stand nach `PERSONEN_STAND_MAX_TAGE` blockiert. Wiederholt sich „aufgehoben" wöchentlich, ist das dieser Fall.
- Fällt eine Kommune länger als acht Wochen aus, blockiert ihr veralteter Stand den Lauf. Dann ist `PERSONEN_OHNE=<slug>` am Job die Entscheidung, sie auszulassen; ihre Personen fallen damit aus dem Index, der Stammdaten-Diff meldet sie aber nicht als ausgeschieden (`person_changes.publiziere(ohne_kommunen=…)`).
- Stände schreibt jeder Lauf für die gescrapten Kommunen, auch wenn er den Index nicht schreibt: der Scrape war gut, und sonst entstünde nach dem Deploy nie ein erster Stand, solange eine Kommune mit Bestand blockiert.

### Portal-Sperre: Pause für alle Jobs, kein Ausfall des Kalenders
Sperrt ein Portal uns (`portal_block.PortalGesperrt`, Sperrseite mit „Zu viele Zugriffe"), vermerkt der erste Job, der es sieht, den Slug in `data/portal-sperre.json` (`portal_sperre.py`). Stundenlauf, Sitzungskalender und Personen-Job fragen einen pausierten Slug dann gar nicht mehr an: 24 h Pause, nach jeder weiteren gesperrten Probe doppelt so lang, gedeckelt auf eine Woche (`PORTAL_SPERRE_PAUSE_STUNDEN`). Nach der Pause probt der nächste Lauf mit einem Abruf. Vorher fragten die Jobs weiter stündlich an und verlängerten eine Rate-Sperre womöglich selbst.
- **Erkennung am Abruf aller Adapter** (`portal_block.py`): `make_session` hängt die Prüfung an `send`, sie sieht die fertige Antwort nach Gate-Hook und Redirects. Zwei Signale, beide belegt: die Wicket-Sperrseite (`message_text` „Zu viele Zugriffe", nur HTML/XML bis 64 KiB, darüber wäre der Satz Inhalt eines Dokuments) und HTTP 429 nach erschöpftem Retry (`RetryError`). Keine Sperre sind „Zugriff verweigert" (ALLRIS classic, Konfiguration), Gate-Seiten (eigener Weg über `gate.py`), 403/503 und 200 mit null Zeilen.
- **Geschluckte Sperre:** die Pool-Pässe fangen die Ausnahme je Fetch als Einzelfehler. Der Wächter merkt sich den Befund je Host, bevor er wirft; `portal_block.vergessen()` vor und `portal_block.pruefen(...)` nach jeder Kommune (`scrape_incremental._run_passes` je Pass, `scrape_sitzungskalender._verarbeite_alle`, `build_personen_all.scrape_alle`) werfen ihn erneut, damit der `ist_sperre`-Zweig greift. Der Kalender verwirft dabei die still gekürzte Liste der Kommune.
- **Signal ist der Slug-Deadman des Stundenlaufs** (`HC_PING_<SLUG>`): ohne Anfrage kein Ping, er bleibt rot, solange die Sperre gilt. Der Personen-Job bleibt dabei grün, solange der Stand der Kommune gedeckt ist (Abschnitt „Ausgefallene Kommune im Personen-Job").
- **Sitzungskalender:** eine gesperrte oder pausierte Kommune zählt nicht als Fehler; `HC_PING_SITZUNGEN` pingt Erfolg mit „Portal gesperrt, ausgelassen: <slug>" im Rumpf.
- **Stundenlauf:** eine Sperre bricht die Kommune ab, ohne zweiten Pass und ohne Retry am Laufende.
- **Ende der Sperre:** läuft ein vermerkter Slug wieder sauber, löscht der Job den Vermerk und mailt einmal „Portalsperre <slug> aufgehoben" mit dem Nachlauf, den kein Job selbst fährt.
- **Keine Abrufe vor Ablauf der Pause.** Die Pause läuft ab, erst danach probt der nächste reguläre Lauf mit einem Abruf; wer vorher von Hand anfragt, verlängert eine Rate-Sperre womöglich selbst.

### Abdeckungs-Wächter des Personen-Jobs (`abdeckung.py`, seit 2026-09-29)
Der Personen-Lauf kann grün enden und trotzdem eine Kommune ohne Bürgermeister, ohne Rat oder mit Ratsmitgliedern ohne Fraktion veröffentlichen („0 von 24 Bürgermeistern", „33 von 46 ohne Fraktion"). Nach dem Write misst `abdeckung.waechter` jede Kommune gegen die Invarianten aus `docs/abdeckung-pruefen.md` und mailt **einmal je Lauf** alles, was seit dem letzten Lauf **neu** bricht.
- **Mail, nie Deadman:** der Lauf war gesund, gebrochen ist die Abdeckung. Wirft nie; ein Fehler im Wächter kostet die Messung, nicht den Lauf (Log `[abdeckung] WARN`). Jeder gesunde Lauf loggt `[abdeckung] N Kommunen gemessen, M mit neuem Bruch`.
- **Nur Übergänge:** ein Befund, der schon beim letzten Lauf bestand, meldet sich nicht erneut; der erste Lauf legt nur den Ausgangsstand an. Dazu zwei Einbruch-Regeln gegen den letzten Lauf: Fraktionsquote im Rat fällt um 0,25 oder mehr, Ratsgröße springt um `max(3, 20 %)`.
- **Nur Voll-Läufe:** ein Lauf mit `--slug` misst nicht (Log „Teil-Lauf"), weil er nur einen Teil der Profile sieht; mit `PERSONEN_OHNE` ausgelassene Kommunen zählen als Voll-Lauf.
- **Nicht zugestellt:** scheitert der Versand, behalten die gemeldeten Kommunen ihren alten Stand, der nächste Lauf meldet den Übergang erneut.
- **Belegte Quellengrenzen** (`paritaet.QUELLENGRENZEN`, Merkmale `spitzenamt`, `fraktionen`; je Rat `abdeckung.RAETE_OHNE_FRAKTION`) und Doppelspitzen (`abdeckung.DOPPELSPITZEN`) sind keine Befunde. Stand: `data/abdeckung-stand.json`.
- **Gesperrte Portale** (`data/portal-sperre.json`) misst der Wächter nicht; ihr Stand bleibt, bis die Sperre fällt.
- **Zählweise:** jede Messung trägt `zaehlung` (`abdeckung.ZAEHLUNG`). Ändert sich die Zählweise, vergleicht der erste Lauf danach Größe und Quote nicht, sonst meldete er einen Sprung, den es an der Quelle nicht gab.
- Den ganzen Befundstand von Hand: `./.venv/bin/python abdeckung.py [--slug <slug>]` (liest die öffentlichen Artefakte, rund 2,5 min).

### Abdeckungs-Halt: Rat oder Spitzenamt fällt neu weg (seit 2026-09-29)
Entschieden ist: verliert eine Kommune im frischen Scrape ihren Rat oder ihr Spitzenamt, das beim letzten Lauf noch da war, geht der kaputte Stand nicht live. `build_personen_all._halte_abdeckung` misst vor dem Write (`abdeckung.halte_pruefen`, dieselbe Messung wie der Wächter), lädt den letzten Stand der Kommune zurück (`stammdaten_stand`, wie bei einer ausgefallenen) und baut die Profile neu.
- **Auslöser:** `abdeckung.HALTE_BEFUNDE` (`rat_fehlt`, `spitzenamt_fehlt`), nur NEU gegen den gemessenen Stand in `data/abdeckung-stand.json`; belegte Quellengrenzen gelten. Alle anderen Befunde gehen live, der Wächter meldet sie danach.
- **Mail, Ping grün:** der Scrape lief, gebrochen ist die Abdeckung. `abdeckung.halte_melden` mailt einmal je neuem oder verschärftem Halt („alter Stand gehalten") mit Stand-Datum und Frist; der Marker `zurueckgehalten` im Stand verhindert die Wiederholung. Der Deadman-Ping bleibt `success` und trägt den Halt im Text.
- **Frist und guter Stand:** gehalten wird nur auf einen Stand, der höchstens `PERSONEN_STAND_MAX_TAGE` (56) alt ist und belegt Rat und Spitzenamt hat: jeder Stand trägt seit 2026-09-29 die Befunde seines Laufs (`befunde`), ein Stand ohne sie gilt als ungeprüft. Die gehaltene Kommune schreibt keinen neuen Stand; nach der Frist geht der frische Stand live, und der Wächter meldet den Bruch.
- **Canonical-IDs:** der Halt liegt vor `save_canonical_ids`, der kaputte Bau pinnt keine ID; der zweite Bau nutzt dieselbe Registry wie der erste.
- **Alle gehalten:** kein Write, Ping `fail` („alle Kommunen gehalten"), die Halte-Mail kommt trotzdem.
- **Legitimer Wegfall** (Rat umbenannt, Amt unbesetzt): ein Einmal-Lauf mit Freigabe, `gcloud run jobs execute ratsmonitor-personen --region europe-west3 --update-env-vars ABDECKUNG_FREIGABE=<slug>` (oder `=alle`); der Wächter meldet den Bruch einmal, danach ist er Ausgangsstand. Nie dauerhaft am Job setzen, sonst ist der Halt für die Kommune bis zum nächsten Redeploy aus.
- **Nur Voll-Läufe**, und nicht, wenn der Lauf ohnehin blockiert. Ein Fehler vor dem Zurückladen lässt den Lauf wie bisher schreiben (Log `[personen-all] WARN Abdeckungs-Halt ausgefallen`); ein Fehler beim Zurückladen wirft wie jeder DB-Fehler.
- **Log:** `[abdeckung] HALTEN <slug>: <befunde>`, `[personen-all] <slug>: ABDECKUNG gehalten`. Der Handlauf `abdeckung.py` zeigt für eine gehaltene Kommune den veröffentlichten alten Stand; die frischen Befunde stehen in Mail und Log.

### Leer-Signal des Beratungsfolge-Nachtrags (seit 2026-09-17)

Der nächtliche Pass `beratungstermine.run` trägt Sitzungstermine **und** Ergebnisse in die
Beratungsfolge nach. Er war bis zum 17.09.2026 faktisch **unüberwacht**: ein Abruf-Fehler je
Kommune verschwand in einer `print`-Zeile, ein Wurf des ganzen Passes wurde in
`build_fulltext_db._termine_nachtragen` geschluckt, und der Rebuild-Deadman pingte trotzdem
grün — der Volltext-Bau lief ja weiter.

Der typische Defekt ist hier nicht der Wurf, sondern **Status 200 mit null Zeilen**: die
Meeting-Liste kommt, die Tagesordnungen kommen, und trotzdem steht keine einzige
consultation-Referenz oder kein einziges `result` mehr darin (umbenanntes Feld, umgebautes
RIS, WAF-Gate-Seite). Der Pass hätte dann schlicht nichts nachzutragen und sähe gesund aus.

`beratungstermine.lauf_gesund(stats)` ist das eigene Signal. Es meldet ungesund, wenn

- eine Kommune einen Abruf-Fehler im Befund trägt,
- oder eine Kommune mit mindestens `BERATUNG_LEER_MINDEST` (10) Sitzungen **mit Tagesordnung**
  null Termin-Referenzen liefert,
- oder eine Kommune mit dem Registry-Flag `ergebnis_am_top` dabei null Ergebnis-Referenzen
  liefert.

Zwei Dinge daran sind Absicht. **Gemessen wird die Karte, nicht der Ertrag:** sind alle Felder
längst gefüllt, trägt ein kerngesunder Lauf null nach. Und **unter der Schwelle schweigt der
Wächter**: Sommerpause, ein enges `--since` und eine frische Kommune sind keine Störung. Eine
OParl-Kommune, die das Ergebnis gar nicht führt, setzt `ergebnis_am_top: False` in
`adapter_oparl.CITIES` — sonst alarmierte sie jede Nacht.

Erfolgs-Ping: `HC_PING_BERATUNGSFOLGE`, abgesetzt im `-fulltext-rebuild`-Job und NUR bei
`lauf_gesund`. Kein `/fail`-Ping (Projektregel). `pingwache.REBUILD_PINGS` hält die Verdrahtung
gegen die Ping-Literale dieses Jobs — der Kopplungstest prüfte bis dahin nur den Stundenlauf und
den Nachlauf, der Rebuild-Job fiel durch das Raster.

### Leer-Signal des Nachlese-Laufs der Beratungsfolge (`beratung_nachlesen.lauf_gesund`, seit 2026-10-14)

Der Job `ratsmonitor-beratungen` liest nachts die Beratungsfolge offener Vorlagen an der Quelle neu (`docs/sitzungen-termine.md`, Nachtrag 2026-10-14). Ein gesunder Lauf ändert oft nichts, gemessen wird deshalb, ob die Quelle noch Stationen liefert. Ungesund, wenn

- es Kandidaten gab und nichts abgerufen wurde,
- eine Kommune ein Gate meldet (`session._gate_blocked`, WAF-Seite mit Status 200),
- bei mindestens `BERATUNG_NACHLESEN_LEER_MINDEST` (10) Abrufen einer Kommune die Hälfte scheitert, keine einzige Station kommt oder die Hälfte der Vorlagen, die eine Folge HATTEN, leer zurückkommt (umgebautes Markup).

Gesperrte und pausierte Portale (`portal_sperre`) zählen nicht; der Lauf vermerkt eine neue Sperre, hebt aber keine auf (das mailt der Stundenlauf). Erfolgs-Ping `HC_PING_BERATUNG_NACHLESEN` nur bei gesundem Voll-Lauf (ohne `--slug`/`--limit`/`--dry-run`), Rumpf mit den Kennzahlen je Kommune; kein `/fail`. Grace 48 h wie beim Planzeiten-Nachtrag: der Lauf ist idempotent, eine ausgefallene Nacht holt die nächste nach. `pingwache.NACHLESEN_PINGS` hält die Verdrahtung (Bereich `nachlesen`).

### Planzeiten-Nachtrag: großzügiger Deadman (seit 2026-09-23)

`build_fulltext_db._planzeiten_nachtragen` (→ `sitzungszeiten.run`) pingt `HC_PING_PLANZEITEN` nur bei `sitzungszeiten.lauf_gesund` (Einladungen vorhanden und mindestens ein Text lesbar). Der wahrscheinlichste stille Defekt ist eine geänderte Sidecar-Ableitung (`build_fulltext_db._session_docid`): dann ist jeder Text „leer", und der Lauf sähe ohne dieses Signal gesund aus.

**Grace 4 Tage statt 6 Stunden**, weil ein Ausfall nichts verliert: der Pass schaut 120 Tage zurück und ist idempotent, der nächste gesunde Lauf trägt alle ausgefallenen Nächte vollständig nach. Ein Ausfall kostet nur Uhrzeiten vergangener Sitzungen, falsche entstehen nicht (die hält der Guard in `s3sitzungen` fern, der an diesem Pass nicht hängt). Alarm kommt deshalb erst nach vier ausgefallenen Nächten in Folge, am Morgen des fünften Tages.
