# Kommunen-Übersicht: was wird wo wie erfasst

> **Diese Datei muss aktuell gehalten werden.** Sie ist die Single Source of Truth für „welche Kommune, welches RIS, welcher Adapter, welche Besonderheit". Bei jeder Änderung mitpflegen: neue Kommune, Adapter-Umbau, geänderter Horizont, neue Pipeline (OCR/Themen/Summaries), neuer Cron, neuer robots.txt-Befund.
>
> Ab Werk sind **27 Portale** eingetragen. Abgerufen wird nur, was die robots.txt des Portals für unseren User-Agent erlaubt (`robots_txt.py`). Den Befund je eingetragenem Portal hält [robots-befund.md](robots-befund.md) fest. Der Code der Familien OParl, regisafe und ALLRIS net bleibt, auch wenn ab Werk keine Kommune auf ihnen liegt; ihre Abschnitte beschreiben, was ein Portal dieser Familie leistet. Wer ein Portal einträgt, prüft vorher die robots.txt (`python3 robots_befund.py --url <basis>`).

## 1. Kommunen und Adapter

**27 Portale, 3 RIS-Familien mit eingetragenen Kommunen:** 21 auf SOMACOS Session, 5 auf more! rubin, 1 auf ALLRIS classic. Die Familien OParl, regisafe und ALLRIS net haben ab Werk keine eingetragene Kommune. Der Code bleibt, die Parser-Tests laufen über Test-Konfigurationen (`tests/portal_cfgs.py`).

Dazu, außerhalb der Registries: die **Osnabrücker Bürgerforen** (`scrape_buergerforen.py`), eine TYPO3-Website, kein RIS; Forumsseiten mit Protokoll-PDFs direkt im HTML (§2), nicht im Volltext-Index (§8). Ihre robots.txt erlaubt den Abruf; der Stundenlauf ruft sie nicht auf, gestartet wird das Skript bei Bedarf von Hand.

Die Registries (`CITIES`-dicts je Adapter) treiben alles: stündlicher Lauf, Stammdaten, `ALL_SLUGS`. Eine neue Kommune derselben RIS-Familie ist ein Registry-Eintrag, kein Code, **mit einer Einschränkung:** für ein AMT gilt das nicht. Ein Amtsportal trägt bis zu drei Dutzend eigenständige Gemeinden, und die Kommune je Vorlage, Sitzung und Gremium daraus zu lesen ist Adapter-Arbeit (§1.10), keine Registry-Zeile.

### OParl (JSON-API): `adapter_oparl.py`

Ab Werk ohne eingetragene Kommune.

`adapter_oparl` ist cfg-getrieben (`CITIES["<slug>"]` mit `base`/`body`/`endpoints`/`page_size`); alle Funktionen verlangen eine cfg (ohne cfg wirft der Adapter einen `ValueError`; ein Kiosk für Fotos und Kontakte wird über `kiosk: True` zugeschaltet). Zwei Dialekte: cc-eGov nutzt Plural-Endpunkte (`papers`) und unterstützt `?size=`, RIM nutzt Singular (`paper`) und ignoriert `size` (fix 25/Seite). Bei RIM trägt `web` kein VOLFDNR/SILFDNR, die `source_id` kommt aus dem OParl-`id`-Tail.

**Ein Listing-Durchgang ist keine Vollständigkeitsgarantie.** Die Meetings-Liste kann dieselben Sitzungen in zwei Läufen mit unterschiedlich vielen Dokumenten liefern (eingebettete `agendaItem`-Blöcke, an denen die `resolutionFile`-Auszüge hängen). Sehen kann das nur `verify_backfill.py` (Quellen-Listing gegen Bucket); `build_s3_index --check` und `paritaet.py` vergleichen nur eigene Ableitungen. **Regel für jeden Lauf mit weitem Fenster: scrapen, verifizieren, bei Lücken erneut scrapen, erneut verifizieren.** Für ein Archiv-Fenster schaltet `OPARL_VOLLSCAN=1` den Frühabbruch und den Seiten-Deckel von `_list_since` ab (die Liste ist nur nach id sortiert, nicht streng nach Datum).

### SOMACOS Session (HTML `.asp` / `.php`): `adapter_session.py`

| Kommune | Slug | Host |
|---|---|---|
| Melle | `melle` | `session.melle.info/bi/` |
| Bersenbrück (SG) | `bersenbrueck` | `ris.bersenbrueck.de/bi/` |
| Georgsmarienhütte | `georgsmarienhuette` | `gmh.ris.itebo.de/bi/` |
| Hilter a.T.W. | `hilter` | `hilter.ris.itebo.de/bi/` |
| Bad Laer | `badlaer` | `badlaer.ris.itebo.de/bi/` |
| Bad Rothenfelde | `badrothenfelde` | `rothenfelde.ris.itebo.de/bi/` |
| Glandorf | `glandorf` | `glandorfris.itebo.de/bi/` |
| Bohmte | `bohmte` | `bohmteris.itebo.de/bi/` |
| Bad Essen | `badessen` | `badessenris.itebo.de/bi/` |
| Samtgemeinde Neuenkirchen | `neuenkirchen` | `neuenkirchenris.itebo.de/bi/` |
| Samtgemeinde Fürstenau | `fuerstenau` | `fuerstenauris.itebo.de/bi/` |
| Bramsche | `bramsche` | `ris.stadt-bramsche.de/bi/` |
| Belm | `belm` | `belmris.itebo.de/bi/` |
| *Gemeinde Wangerland* | `wangerland` | `ratsinfo.wangerland.org/bi/` |
| *Gemeinde Sande* | `sande` | `ratsinfo.sande.de/bi/` |
| *Stadt Wilhelmshaven* | `wilhelmshaven` | `ratsinformation.wilhelmshaven.de/bi/` |
| **Amt Itzehoe-Land** | `itzehoeland` | `sessionnet.amt-itzehoe-land.de/bi/` (PHP, Mandanten BLANK → Karte `mandanten`) |
| Stadt Norden ⁷ | `norden` | `buergerinfo.norden.de/` (ohne `/bi/`, Sitzungsvorlage = Beschlussvorlage) |
| Stadt Norderney ⁷ | `norderney` | `norderney.ris.itebo.de/bi/` (Sitzungsvorlage = Beschlussvorlage) |
| Stadt Aurich ⁷ | `aurich` | `sessionnet.aurich.de/bi/` |
| Landkreis Aurich ⁷ | `lkaurich` | `session.landkreis-aurich.de/buergerinfo/` (PHP) |

**21 Kommunen**: 13 aus dem Raum Osnabrück, 3 aus Friesland und Wilhelmshaven (kursiv), das Amt Itzehoe-Land aus dem Kreis Steinburg (fett) und 4 aus dem Landkreis Aurich (⁷). Überwiegend SessionNet 5.5.5/5.5.6 „bi" mit identischen Masken, also **ein Parser, kein Sonderfall**. Kein Gate. Alle Eigenheiten stehen in der Registry:

- **Pfad:** Ein Multi-Mandanten-Host trägt ein Pfad-Präfix je Kommune (etwa `/<kommune>/bi/`); Norden hat die Masken **direkt unter der Root** (kein `/bi/`).
- **`fraktionen_im_ris: False`**: Hilter a.T.W. führt im RIS gar keine Fraktionen (§6.1).

**Der `.php`-Build (`ext: php`, Amt Itzehoe-Land und Landkreis Aurich).** SessionNet gibt es als ASP- und als PHP-Build: ein PHP-Portal liefert `do0040.php`, `vo0050.php`, `getfile.php` …, und `.asp` antwortet dort 404. Strukturell ist es dieselbe Software, die unveränderten Parser lesen beide Builds. Die Extension steckte an zwei Stellen fest, beim BAUEN der URLs und beim MATCHEN der Links. Gebaut wird cfg-getrieben (`maske(cfg, "vo0050")`), gematcht wird `\.(?:asp|php)` für beide Builds zugleich, statt die Extension durch jede reine Parse-Funktion zu fädeln: der Anker ist ohnehin der Maskenname (`vo0050`, `getfile`, `si0057`, `pe0051`), und ein Portal serviert immer genau einen Build.

**Eigener Timeout (`timeout: 180`, Wilhelmshaven und Amt Itzehoe-Land).** Manche Portale liefern ihre `do0040` in EINEM Stück von mehreren MB und brauchen dafür über 30 s. Der 60-s-Default ist dafür zu knapp, und ein einzelner Read-Timeout sieht im Log aus wie der Ausfall der ganzen Kommune.

**Mandanten-Iteration über `__cpanr` (`mandanten_iterieren: True`, Amt Itzehoe-Land).** `si0040` (Kalender), `gr0040` (Gremien) und `kp0041` (Personen) zeigen **ohne** Mandanten-Parameter nur den Amt-Mandanten. Ohne die Iteration fehlten sämtliche Gremien, Personen und künftigen Sitzungen der Mitgliedsgemeinden, und weil die Mitglieder-Seitenspalte der Sitzungsseite ihr Gremium über einen Namensabgleich `sitzungen.json` ↔ `gremien.json` einblendet, fiele sie dort **still** weg.

**Iteriert wird an der Registry-Fahne, nicht am Vorhandensein eines Dropdowns.** Teilen sich mehrere Ämter einen Host, kann das Dropdown einer Kommune einen **fremden** Mandanten listen; wer es blind abarbeitete, zöge fremde Gremien unter den eigenen Slug. Deckel `MANDANTEN_MAX = 40`. Ein Fehler beim Abruf kippt den Pass nicht, dann läuft die Kommune wie bisher nur auf ihrem Amt-Mandanten.

### ALLRIS classic (HTML `*_r.asp`): `adapter_allris.py`

| Kommune | Slug | Host |
|---|---|---|
| Landkreis Osnabrück | `lkos` | `kis.lkos.de/bi/` |

ALLRIS 3.9.5 (CC e-gov), classic ASP, **ISO-8859-1**. Kein Gate, kein OParl, robots.txt 404 (lkos). Der Adapter ruft die öffentlichen Masken ab, die das Portal selbst in seiner Navigation verlinkt; bei lkos sind das die `_r`-Masken (`vo020_r`, `to010_r`, `si018_r`). Für Portale mit anderem Layout wählen Registry-Fahnen die passende öffentliche Variante: `maske_suffix` (Portale, deren Navigation die Masken ohne `_r`-Suffix verlinkt), `sitzungen_quelle: ics` samt `kalender_maske` (keine `si018_r`-Übersicht, Sitzungen aus dem ICS-Export) und `kommune_namen`/`amtseigen` für den Kommune-Split eines Amtes. Nicht zu verwechseln mit ALLRIS *net* (Wicket, `adapter_allrisnet.py`).

### regisafe / Liferay (JSON + HTML): `adapter_regisafe.py`

Ab Werk ohne eingetragene Kommune. Die Befunde unten beschreiben, was ein regisafe-Portal leistet.

comundus regisafe auf Liferay. Sitzungsliste als JSON (`loadSessions`, ein Request pro Jahr, ohne Login/CSRF), Sitzungsdetails server-gerendert. Kein Gate, kein Login, kein OParl. Ein Amtsportal führt **viele eigenständige Gemeinden unter EINEM Portal**. Manche Portale hängen unter `/web/guest/` statt `/web/ratsinformation` (dort leitet der zweite Pfad auf die Anmeldung um). Die Mitgliedsgemeinde steckt im Gremiumnamen, in jedem Portal anders geschrieben; aufgelöst wird sie cfg-getrieben über `kommune_stil` (§1.10).

**Klassifiziert wird über `data-type`, nicht über die Beschriftung.** regisafe typisiert jedes Dokument selbst; die sichtbare Beschriftung ist Freitext und führt in die Irre: eine `Sitzungsunterlage` mit dem Titel „Beratung und Beschlussfassung über einen Grundsatzbeschluss…" würde über das Wort „Beschluss" zur **Beschlussübersicht der ganzen Sitzung**. Umgekehrt kann ein `SitzungsunterlageTOP` „Niederschriftsauszug der 9. Sitzung des Ausschusses für …" heißen, also ein Auszug einer FREMDEN Sitzung. Zwei Regeln dazu:
- **Der Auszug wird VOR der Niederschrift geprüft.** Beide Wörter stecken in demselben `data-type` (`Sitzungsniederschriftsauszug`). Gewänne die Niederschrift, wäre der Auszug systemweit ein Vollprotokoll: er löste die `pending_protocols`-Worklist auf und verdrängte in `protokollauszug` die stärkere Fundstelle (dieselbe Falle wie bei Bersenbrücks `PRO`-Marker, §2.1).
- **Eine Ausnahme bleibt.** Die **Anlagen der Niederschrift** tragen denselben `data-type` wie sie selbst („01 Anlage 1 Praesentation zu TOP 5 …" ist eine `Sitzungsniederschrift`). Innerhalb dieses einen Typs entscheidet weiter die Beschriftung, sonst stünde jede Anlage als zweites Vollprotokoll derselben Sitzung im Index. Ein unbekannter `data-type` liefert `None` und fällt auf die Label-Klassifizierung zurück.

**Die Sitzungsvorlage erkennt man am Kürzel „SV", und nur daran.** Manche Portale geben ihren Anlagen denselben `data-type` wie der Vorlage (nur ohne Kürzel), andere hängen an Punkte ganz ohne Vorlage bloße `SitzungsunterlageTOP`-Anlagen. Ohne SV-Kürzel gibt es an einem TOP also **keine** Vorlage; sonst stellte der erste beliebige Button die Kennung, und aus seinem Klammertext würden Vorlagennummern wie „Empfehlungsbeschluss". Aus demselben Grund ist **eine reine Zahl keine Vorlagennummer**: manche Portale schreiben nur die Mandantennummer in die Klammer („Sitzungsvorlage (10)", dieselbe Zahl bei jeder Vorlage einer Gemeinde). Als Nummer ausgegeben wäre sie eine Falschaussage und träfe in der Volltextsuche und in `protokollauszug` wahllos fremde Vorlagen.

**Die Beratungsfolge steht, wenn überhaupt, im PDF, nicht im HTML.** regisafe hat **keine Vorlagen-Detailseite**; das Wort „Beratungsfolge" kommt im HTML nicht vor. Manche Portale drucken die Tabelle auf **Seite 1 des Vorlagen-PDFs**, und zwar vollständiger als alles, was das HTML hergäbe: `adapter_regisafe.parse_beratungsfolge_pdf` liest sie aus den Bytes, die `fetch` ohnehin lädt (kein zusätzlicher Request). Was man dem Code sonst nicht ansieht:
- **Der PDF-Weg ist der einzige vollständige.** Über das HTML ließe sich eine Folge rekonstruieren (die `schriftgutId` ist über Sitzungen hinweg stabil), aber sie verpasst **strukturell jede nichtöffentliche Station**: der öffentliche Sitzungskalender listet keine nichtöffentliche Sitzung.
- **Die Tabelle ist nur über Koordinaten lesbar.** Der reine Textauszug würfelt die Zellen durcheinander (Datum einer Zeile landet neben dem Status der nächsten). `_pdf_zeilen` gruppiert die pdfminer-Textzeilen deshalb nach y-Position und sortiert nach x.
- **pdfminer verschmilzt Nachbarzellen** zu einer Textzeile, in zwei Varianten: `Beschlussfassung  öffentlich` (Status + Öffentlichkeit) und `Ausschuss für Bildung - Jugend - Sport  Vorberatung` (Gremium + Status). Dann trennt nur noch der Wortlaut die Spalten. Dafür ist `_BF_STATUS` da: die Spalte „Zur" kennt genau drei Werte (Vorberatung, Beschlussfassung, Information).
- **Anker einer Zeile ist der Status, nicht das Datum.** Die Spalte „Sitzungsdatum" darf leer bleiben, solange eine Station noch keinen Termin hat (`store.py` führt sie nullable). Über das Datum verankert, hätte so eine Zeile den Block beendet und **alle Stationen darunter still verschluckt**, oft ausgerechnet die Beschlussfassung des Rates. Getestet gegen den reinen Zeilen-Parser.
- **Der Betreff kann auf DERSELBEN x-Position beginnen wie die Tabelle.** Eine Fortsetzungszeile eines umgebrochenen Gremiumnamens ist von ihm über die Koordinate also nicht zu unterscheiden. Getrennt werden sie über den Wortlaut der Zeile davor: ein Gremiumname endet nie auf Komma, Bindestrich oder Bindewort; tut er es doch, hat der Umbruch ihn abgeschnitten (`_BF_ABGESCHNITTEN`, etwa „Ausschuss für Klimaschutz, Planen und" + „Bauen").
- **Fehlt der Block, liefert der Parser still `[]`.** Der WARN „Tabellenkopf unbekannt" feuert nur, wenn der Block da IST und die Spalten nicht lesbar sind. Für ein Portal ohne Block ist die fehlende Beratungsfolge die Datenlage der Quelle, kein Erfassungsfehler.

**pdfminer läuft im Subprozess, nicht in-process.** Der Parse hängt am stündlichen Job, und pdfminer kann an pathologischen PDFs CPU-gebunden minutenlang blockieren; ein Thread-Timeout griffe wegen des GIL nicht (die Begründung steht ausführlich in `pdftext.py`). `_pdf_zeilen` nutzt deshalb `pdftext._run_python_subprocess` mit hartem Kill nach `REGISAFE_BERATUNG_TIMEOUT` (30 s). Ohne das könnte ein einziges kaputtes PDF das 900-s-Job-Budget aufbrauchen und die Deadman-Pings **aller** Kommunen mitreißen.

`beschluss` bleibt immer `None`, das Feld gibt die Quelle nicht her. Tests: `test_adapter_regisafe_beratungen.py`.

### more! rubin (JSON-API): `adapter_gremieninfo.py`

**`Disallow: /documents.php` betrifft den Adapter nicht.** Die rubin-Portale sperren in ihrer robots.txt `/documents.php`; der Adapter lädt Dokumente über die `documentUrl`, die das API an jedes Objekt hängt (`/api.php?document_type_id=…`). Dieselbe URL nutzt die Oberfläche des Portals für jeden Besucher (geprüft am 27.11.2026 im Frontend-Bundle von amt-insel-sylt.gremien.info: Downloads laufen über `attachment.documentUrl`, `documents.php` kommt dort nicht vor). Es ist also der reguläre Weg, kein Umweg um eine Sperre. Ändert ein Portal seine Downloads auf `documents.php`, gilt dessen Sperre auch für uns.

| Kommune | Slug | Host |
|---|---|---|
| Amt Landschaft Sylt | `amtsylt` | `amt-sylt.gremien.info/` |
| Gemeinde Sylt | `gemeindesylt` | `westerland.gremien.info/` |
| *Stadt Papenburg* | `papenburg` | `papenburg.gremien.info/` |
| *Stadt Uetersen* | `uetersen` | `ratsinfo.uetersen.de/` (eigene Domain, gleiche `api.php`) |
| Gemeinde Dornum ⁷ | `dornum` | `dornum.gremien.info/` (wie Papenburg ohne öffentliche Niederschrift) |

**Die einzige Quelle ohne HTML.** Hinter dem Vue-Frontend der Portale liegt ein **offenes JSON-API unter `/api.php`: kein Login, kein Cookie, kein CSRF-Token, kein Gate.** Damit ist das die einzige Familie, bei der überhaupt nichts geparst werden muss; es gibt nur Felder umzubenennen (der Adapter braucht kein BeautifulSoup). Die Software führt zwar auch OParl, hat es je Mandant aber **abgeschaltet** (`/oparl` antwortet „OParl is not active"); das API ist ohnehin reicher: Beratungsfolge mit Status, Anwesenheit, Raum samt Adresse. Jedes Objekt trägt seine fertige `documentUrl`, URLs werden nicht selbst gebaut.

Benutzte Endpunkte:

| Endpunkt | Wofür |
|---|---|
| `?id=calendar&action=get&from=YYYY-MM&to=YYYY-MM&view=list` | Kalender über beliebig viele Monate in EINEM Request; trägt Uhrzeit, Raum samt Adresse und `niederschrift_status` |
| `POST ?id=submissions&action=search&kriterium=vl&from=&to=&entry=` | Vorlagen-Recherche (multipart), nach Datum absteigend, Blätterung über `entry` |
| `?id=submissions&action=get&submission_id=<id>` | Vorlagendetail: Federführung, Anlagen, Beratungsfolge |
| `?id=meetings&action=get&meeting_id=<id>&with_agenda_item_documents=true` | Sitzungsdetail: Dokumente, Tagesordnung, Teilnehmer |
| `?id=organizations&action=bodies` / `&action=body&body_id=<id>` | Körperschaften (= die Kommunen hinter einem Portal) und ihre Gremien |
| `?id=committees&action=get&committee_id=<id>` | Gremium samt Mitgliedern, nach Fraktion gruppiert |

**Ein Portal trägt mehrere Körperschaften.** `amt-sylt` führt neben dem Amt die Gemeinden Hörnum, Kampen, List auf Sylt und Wenningstedt-Braderup sowie einen Schulverband; `westerland` die Gemeinde Sylt und vier Zweckverbände. Die Kommune kommt deshalb aus der **Körperschaft des Gremiums** (`Koerperschaftsnummer` → Name der `body`), nicht aus der Portal-Stadt. Verbände nennen keine Gemeinde und fallen aufs Portal zurück, sie gehören ihm ja (§1.10).

**Die `ni_`-Falle, die eine Stelle, an der diese bequeme Quelle beißt.** Sobald die Niederschrift eintrifft, stellt die Quelle **der Sitzungsnummer** ein `ni_` voran („2026-WE-BA-218" → „ni_2026-WE-BA-218") und füllt erst dann `nummer_si` mit der Original-Nummer. **Die `compositeId` der Dokumente beginnt mit derselben Sitzungsnummer und bekommt das Präfix mit.** Roh übernommen stünde dieselbe Sitzung danach ein **zweites** Mal im Index (einmal mit Einladung, einmal mit Protokoll) und **jedes Dokument ein zweites Mal in GCS**: der Objektschlüssel trägt die Kennung, und die Objekt-Existenz IST unser Dedup. Doppelt in GCS heißt doppelt in der Volltextsuche (`build_fulltext_db` enumeriert den Bucket), und zwar ausgerechnet beim **Protokoll-Übergang**, um den es dem Projekt geht. Anker ist deshalb konsequent die Nummer OHNE Präfix (`_ohne_ni`, angewandt in `_sitzungs_id` UND in `_dokument`); den Detail-Abruf nimmt die API in beiden Schreibweisen an.

**Fraktionssitzungen fallen raus.** Sie sind parteiinterne Termine, keine Gremiensitzungen, und sie tragen nie eine Niederschrift (Gemeinde Sylt führt rund hundert davon im Jahr, keine einzige mit Protokoll). Im Sitzungsindex wären sie lauter leere Einträge.

**Späte Protokolle sind hier direkt erkennbar** (`niederschrift_status` steht schon am Kalender-Objekt); kein anderes RIS sagt so früh, ob eine Niederschrift vorliegt (s. §3). Ebenfalls quellenseitig da, aber noch ungenutzt: `updated_at` an jedem Objekt (inkrementeller Lauf als reiner Zeitstempelvergleich) und ein serverseitiger PDF-Volltextindex.

**Archivtiefe** (gezählt über `action=search` mit leerem Suchstring, `result_count`): Amt Sylt **5.092 Vorlagen + 1.346 Sitzungen ab 2014**, Gemeinde Sylt **5.414 + 3.897 ab 2006**. Für das geplante 12-Jahres-Archiv die ergiebigste Quelle im ganzen Bestand.

### ALLRIS net / Wicket: `adapter_allrisnet.py`

Ab Werk ohne eingetragene Kommune; Gruppe D des Stundenlaufs hat damit nichts zu tun und endet sofort (wie Gruppe B für regisafe). Die Befunde unten beschreiben, was ein ALLRIS-net-Portal leistet.

**Nicht zu verwechseln mit ALLRIS *classic*** (`adapter_allris.py`, Landkreis Osnabrück): dort CC e-gov mit `vo020_r`/`to010_r`-Masken und ISO-8859-1, hier **ALLRIS net 4.1.7 auf Apache Wicket**, dieselbe Software, für die `scrape_vorlagen.py` geschrieben ist.

**Der Schlüssel zum ganzen Portal in einem Satz: die Übersichten sind Wicket-AJAX, die Detailseiten sind server-gerendert.** Wer `vo040`, `si010` oder `gr010` schlicht abruft, bekommt 20 KB Gerüst und null Zeilen; die Tabelle liegt in einer zweiten Antwort, deren URL in einem `Wicket.Timer.set(...)` im HTML steht und pro Session-Render einen anderen Zähler trägt („0-1.0-", „2-1.0-", …). Sie wird deshalb bei JEDEM Aufruf frisch aus dem HTML gelesen (`ajax_url`), mitzuführender Zustand entsteht dabei nicht. `vo020`, `to010`, `gr020` und `kp020` sind dagegen ganz normale HTML-Seiten.

**Weil die Detailseiten server-gerendert sind, erbt der Adapter aus dem Bestand:** `vo020` liest `scrape_vorlagen.extract_documents` und `parse_beratungsfolge` unverändert; `kp020` **IST** die ALLRIS-net-Kiosk-Seite, für die `adapter_oparl.parse_kiosk_person` schon existiert (Foto, Kontakt, Partei-Regeln); Session-Infra und `sanitize` kommen ebenfalls aus `scrape_vorlagen`.

**Die Datums-Bisektion: das Fenster IST die Angabe.** Die Trefferliste hat vier Spalten (`vonr`, `betreff`, `filterSelectAT`, Art), ohne Freigabedatum. Auf `vo020` steht es ebenfalls nicht, dort nur der Status „(Vorlage freigegeben)" **ohne Datum**. Sortiert und gefiltert wird aber genau danach: die Überschrift lautet „Ergebnisse sortiert nach: Vorlage freigegeben", und `BEGINN`/`ENDE` wirken **serverseitig** auf dieses Datum. Wer das Fenster bis auf einen einzelnen Tag herunterteilt, kennt damit das Freigabedatum jeder gefundenen Zeile exakt. Die Bisektion ist also nicht bloß der Weg um die Wicket-Blätterung herum, sondern die **Messung selbst**, geraten wird nichts.

Zwei Voraussetzungen und eine Sparregel:
- **`ENDE` ist INKLUSIV.** Sonst verlöre die Teilung `[b, mitte]` / `[mitte+1, e]` genau die Vorlagen des Tages `mitte`; ein Fenster `[d, d]` liefert die Vorlagen des Tages d.
- **Abgebrochen wird an der ZEILENZAHL, nicht an der gemeldeten Gesamtzahl.** Eine Antwort ist erst vollständig, wenn sie so viele Zeilen trägt, wie sie meldet.
- **Ein leeres Fenster wird abgeschnitten, nicht weiter geteilt** (`total == 0` → sofort zurück). Die Kosten wachsen damit mit der Zahl der **Tage mit Vorlagen**, nicht mit der Fensterlänge (einige Abrufe je aktivem Tag).

**Warum die genaue Teilung nicht optional ist.** Es gibt einen Sparmodus (`genau=False`, CLI `--grob`): er hört auf zu teilen, sobald eine Antwort auf eine Listenseite passt, liefert denselben Bestand, aber **kein Freigabedatum**. Der stündliche Lauf ist der EINZIGE regelmäßige Aufrufer; stünde er auf `False`, bliebe das Datum in der Produktion für immer leer. Und ein leeres Freigabedatum ist teuer: `frontend/lib/heute.ts` **überspringt jede Vorlage ohne Freigabedatum**, die Explorer-Standardsortierung `date_desc` stellt sie hinter den gesamten Bestand, und jede Zeitraum-Pille filtert sie weg; die Kommune wäre im Kernprodukt praktisch unsichtbar. `--grob` bleibt der Notausgang, falls Portal-Last oder Laufzeit doch zum Problem werden.

Verworfene Näherungen, ausdrücklich: das erste Sitzungsdatum der Beratungsfolge läge bei frischen Vorlagen in der **Zukunft** und machte die Sortierung „was ist neu" falsch statt ungenau; die VOLFDNR taugt nicht als Ordnung (eine niedrigere Nummer kann später freigegeben sein).

**Nebenbefund: eine Vorlage kann MEHRERE Freigabe-Ereignisse tragen** und taucht dann in mehreren Ein-Tages-Fenstern auf (das Portal zählt sie über beide Tage hinweg trotzdem nur einmal). Im Index steht EIN Feld, es gewinnt das **jüngste** Datum, denn „zuletzt neu herausgegeben" ist die Frage, die der Heute-Feed und die Standardsortierung stellen. Ausdrücklich so entschieden und nicht der Reihenfolge der Rekursion überlassen, damit ein Umbau der Traversierung die Bedeutung des Feldes nicht still ändert. Am Ende jedes Laufs steht eine billige Schlussprobe: die Wurzel hat gesagt, wie viele Vorlagen im Fenster liegen; kommen weniger an, soll das auffallen statt als kleinerer Bestand durchzurutschen.

**Zwei Eigenheiten fürs Betreiben:**
- **Nicht jede Vorlage hat ein PDF.** ALLRIS net führt Vorlagen, deren Inhalt ausschließlich im RIS-HTML steht; die Dokumentenspalte trägt dann nur den deaktivierten Platzhalter. `fetch` meldet dafür `error="keine Dokumente"` (dieselbe Antwort wie in allen bestehenden Adaptern); der Lauf zählt das als Fehler und versucht es in der nächsten Stunde erneut. Das ist Log-Rauschen, kein Alarm.
- **Die Niederschrift kommt lange nach der Sitzung**, deshalb ein eigener Horizont `PROTO_HORIZON_DAYS = 120` statt der generischen 60 (§3).

Die Raten des Adapters sind konservativ: Pausen ≥ 0,5 s, 2 Worker, kein Massendownload.

**Samtgemeinde-Trennung:** Bersenbrück, Neuenkirchen und Fürstenau sind je **ein** Portal-Slug; die Mitgliedskommune kommt aus dem Mandanten-Freitext (`doktypen.kommune_from_dienststelle`) und wird im Frontend über `SAMTGEMEINDEN` (`frontend/lib/filter-sort.ts`) zu Unter-Chips aufgelöst.

**`kommune` ist nie leer.** Alt-Einträge aus der Zeit vor dem Fallback in `s3index.to_index_record` fasst der **additive** Merge nie wieder an. Geheilt wird deshalb am Chokepoint `s3index.write_index` (`heal_kommune`), zusätzlich meldet `audit`/`build_s3_index.py --check` die Lücken als Drift, damit auch der Nacht-Rebuild sie schließt, wenn der Stundenlauf mangels neuer Vorlagen gar nicht schreibt. Zwei Regeln, die man dem Code sonst nicht ansieht:
- **Nur auffüllen, nie neu berechnen.** Ein gesetzter Wert bleibt, sonst zöge die Heilung aus dem Freitext eine falsche Kommune (real: `FD 8 Gesundheitsdienst für Landkreis und Stadt Osnabrück` an einer **Kreis**-Vorlage).
- **Der Rückfall ist nicht schlicht `stadt`.** Erst die Mitgliedsgemeinde aus dem Mandanten (`kommune_from_dienststelle(..., nur_mandant=True)`: der Freitext muss GANZ die Kommune sein), dann die Portal-Stadt. Ein pauschales `stadt` machte aus Bersenbrücker Alt-Einträgen (Gemeinde Rieste, Stadt Bersenbrück, …) Samtgemeinde-Einträge und veränderte die Kommunen-Kennzahl des Explorers (`memberFacet ?? stadtFacet`).

## 1.9 Sitzungstermine in der Beratungsfolge

> Der Job `ratsmonitor-beratungen` liest die Beratungsfolge offener Vorlagen nachts an der Quelle neu (neue Stationen, verschobene Termine, Ergebnisse); Regeln in `docs/sitzungen-termine.md`.

Woher der Termin eines Beratungsschritts kommt, hängt an der Familie:

| Familie | Woher der Termin kommt |
|---|---|
| Session | steht in derselben Quelle wie das Gremium (undatierte Stationen erfasst, `docs/sitzungen-termine.md`) |
| more! rubin | `consultations` mit Status und Termin an der Station |
| regisafe | aus der PDF-Tabelle, wo das Portal sie druckt (Abschnitt regisafe oben) |
| **ALLRIS classic** (lkos) | aus der Beratungsfolge auf `vo020_r`, s. u. |
| ALLRIS net | aus der Beratungsfolge auf `vo020` |
| **OParl RIM** | `consultation.meeting` → Termin der Sitzung |
| **OParl cc-eGov** | Rückwärts-Join über `agendaItem.consultation` + Sitzungskalender + TOP-Namen (s. 1.9.1) |

**ALLRIS classic rendert jede Station als ZWEI Tabellenzeilen.** Die erste nennt Gremium (Nominativ) und Beratungsabsicht, die zweite („Sitzung des Kreisausschusses") den Termin und das Ergebnis. Als zwei Einträge gelesen stünde die Beratungsfolge doppelt im Explorer, die Gremiennamen im Genitiv, das Datum losgelöst vom Gremium. `adapter_allris._parse_beratungsfolge` verschmilzt beide Zeilen zu EINEM Eintrag, dieselbe Regel, die der ALLRIS-net-Fallback `scrape_vorlagen.parse_beratungsfolge` anwendet. Die Beratungsabsicht („Beratung", „Entscheidung") steht in `status`, das Ergebnis („ungeändert beschlossen") in `beschluss`; erst damit heißt in beiden Feldern kommunenübergreifend dasselbe dasselbe. Fehlt die Absicht, füllt der Bearbeitungsstand aus dem `aria-label` der Farbspalte („Erledigt") den Status.

**OParl nennt den Termin nie am Beratungsschritt**, er steht an der Sitzung. Wie man von hier nach dort kommt, unterscheidet die Dialekte:
- **RIM** hängt eine `meeting`-URL an die consultation. Direkter Treffer.
- **cc-eGov** nennt am Beratungsschritt WEDER Termin NOCH Sitzung. Die Verbindung existiert nur umgekehrt: `agendaItem.consultation` in der Tagesordnung. Und sie erscheint erst **nach** der Sitzung, oft erst mit der Nachbereitung.

`adapter_oparl.termin_map` baut aus den Roh-Meetings **eine** Karte für beide Wege (Meeting-URL und consultation-URL zeigen auf denselben Termin), ohne einen einzigen Zusatz-Request, weil `agendaItem` im Meeting-JSON eingebettet ist. Jeder OParl-Beratungsschritt trägt dafür zwei interne Join-Schlüssel `_consultation`/`_meeting` **im Sidecar**; `s3index._beratungen_for_index` hält sie aus `explorer.json` heraus (der Index geht komplett an jeden Client).

**Für künftige Termine gibt es einen zweiten, quellenunabhängigen Weg:** `beratungstermine.termine_aus_tagesordnung` liest die vom Kalender-Job aufgelösten TOPs aus `sitzungen.json` und bindet `(vorlage_id, Gremium)` an den Sitzungstermin. Steht dasselbe Gremium mehrfach in einer Beratungsfolge (1./2. Lesung), bleibt dieser Weg außen vor; der Name sagt dann nicht, welche Station gemeint ist (gleiche Regel wie bei der TOP-Verknüpfung: bei Mehrdeutigkeit kein Treffer).

**Nachgetragen wird nachts.** `build_fulltext_db._termine_nachtragen` ruft `beratungstermine.run()` im Rebuild-Zweig, direkt nach der Index-Heilung: Sidecars ergänzen, dann `s3index.patch_beratungen`; der additive Index-Merge fasst Bestandseinträge nie an, ein nur im Sidecar ergänzter Termin erreicht den Explorer also nie von selbst. Eine Woche später freigegebene Tagesordnung heißt: Termin am nächsten Morgen sichtbar. Der stündliche Lauf baut die Karte ebenfalls (`TERMIN_RUECKBLICK_DAYS=120` hinter das Vorlagen-Fenster), damit eine neue Vorlage den Termin sofort trägt, sofern die Quelle ihn schon kennt; scheitert der Abruf, läuft der Pass weiter und die Nacht trägt nach. Den Bestand heilt `repair_beratungsfolge.py` (liest die Beratungsfolge je Vorlage neu aus der Quelle, patcht Sidecar + Index).

**Der Termin ist ein Link auf die Tagesordnung der Sitzung** (`frontend/lib/sitzungs-lookup.ts`), gejoint über (Kommune, Gremium, Tag), denselben Schlüssel, den `beratungstermine.py` benutzt. Verlinkt wird **nur, wo eine Tagesordnung erfasst ist**, nicht schon, wo die Sitzung bekannt ist. Eine Tagesordnung steht nur da, wo der Kalender-Job sie geholt hat, und der schaut ausschließlich nach vorn. Der Link ist damit faktisch ein Feature für **künftige** Sitzungen. Regeln in `frontend/CLAUDE.md`.

**Das Frontend sortiert die datierten Stationen chronologisch, undatierte behalten ihren Platz** (`frontend/lib/beratungsfolge.ts`). Bei den HTML-Quellen ist die Tabellenreihenfolge die echte Beratungsfolge; für OParl ist die Frontend-Regel nur noch ein Netz, die eigentliche Ordnung kommt aus Python (nächster Absatz).

**Die OParl-Kette ordnet Python** (`beratungsfolge.ordne_ohne_quellordnung`, angewandt in `s3index._beratungen_for_index`), denn OParl liefert die Stationen oft nicht chronologisch. Die Regel: datierte Stationen chronologisch, bei gleichem Termin nach consultation-ID; undatierte Stationen in consultation-ID-Reihenfolge eingehängt, jede vor die erste Station, die in der Kette später dran ist (Vorberatung/Anhörung → Entscheidung → Kenntnisnahme; ohne Rollenangabe zählt sie wie eine Entscheidung). Zwei Verfeinerungen: eine undatierte Vorberatung steht vor der ersten **Entscheidung**, auch wenn eine Kenntnisnahme zeitlich zwischen den Vorberatungen liegt; eine undatierte Kenntnisnahme steht vor einer Kenntnisnahme mit höherer ID. **Warum die consultation-ID:** sie ist die einzige Spur der RIS-Reihenfolge, die OParl mitliefert. Typischer Fall ist ein nichtöffentlicher Verwaltungsausschuss (strukturell ohne Termin), der sonst hinter der Ratsentscheidung stünde, die er vorbereitet. Erkennungsmerkmal der Quelle ist der Join-Schlüssel `_consultation`, den nur `adapter_oparl.paper_to_record` schreibt; die HTML-Quellen behalten ihre Tabellenreihenfolge. Der Ort ist der Index-Choke-Point und nicht das Sidecar: die Ordnung hängt am Terminstand, und der wächst nachts weiter (s. `docs/index-konsistenz.md`, dort auch, wie eine geänderte Regel den Altbestand erreicht).

Ohne Beratungsfolge bleiben Portale, deren Quelle keine führt (regisafe ohne PDF-Block). Ein Gremium, das nur in Beratungsfolgen vorkommt, aber in keinem öffentlichen Sitzungskalender, steht nicht in `gremien.json`; es ist dann weder im Gremien-Filter wählbar noch im Popover klickbar.

### 1.9.1 Der vierte Weg: der TOP-Name als Brücke

Bei cc-eGov erscheint die consultation-Referenz am TOP erst mit der **Nachbereitung** einer Sitzung, oft Monate später. Ausgerechnet frische Beratungen blieben so ohne Termin, und der Kalender-Weg hilft nicht, weil er nie zurückschaut.

**Die Brücke ist der TOP-Name.** Bei cc-eGov ist er wörtlich der Betreff der Vorlage, dieselbe Verknüpfung, die der Kalender-Job über `top_verknuepfung` schon nutzt. `beratungstermine.termine_aus_meetings` baut daraus dieselbe `(vorlage_id, gremium_key)`-Karte wie `termine_aus_tagesordnung`, aus denselben Roh-Meetings, aus denen `termin_map` entsteht (`adapter_oparl.rohe_meetings_since`: ein Abruf, zwei Karten). Geerbte Regeln: Quell-Kennung schlägt Nummer schlägt Betreff, bei Mehrdeutigkeit kein Treffer, und ein Paar mit zwei Terminen (1./2. Lesung) fällt raus. Was man dem Code sonst nicht ansieht:

- **Das Gremium kommt aus der orgmap, nicht aus dem Sitzungsnamen.** Der trägt Genitiv und Sitzungszähler („Sitzung des Rates der Stadt X (41)"), die Beratungsfolge nennt „Rat der Stadt X". Nur der Organisationsname passt auf beide Seiten; eine gemeinsame Sitzung zweier Gremien bekommt beide Schlüssel.
- **Beim Betreff entscheidet das Sitzungsdatum** (`top_verknuepfung` Regel 4): wiederkehrende Titel (Kredite, Sponsoringleistungen) sind ohne Datum mehrdeutig. Gemeint ist die jüngste gleichnamige Vorlage, die zur Sitzung schon freigegeben war, höchstens `BETREFF_HORIZONT_TAGE` (400) alt. Kalender, Bestandslauf und die Meeting-Karten geben das Datum mit.
- **Der Betreff-Rückfall bleibt auf `top_verknuepfung.BETREFF_SLUGS` beschränkt.** Die Liste steht dort und nicht im Kalender-Job, damit die beiden Speisewege nicht auseinanderlaufen. Bei RIM hängt die Sitzung direkt an der consultation; ein gleichlautender Betreff aus einem anderen Jahr wäre dort ein Risiko ohne Gewinn.

**Die Grenze: nichtöffentliche Gremien ohne veröffentlichte Sitzung.** Veröffentlicht die Quelle zu einem Gremium weder Sitzung noch Termin, bleiben seine Stationen leer, und das ist die Wahrheit der Quelle, kein Erfassungsfehler.

### 1.9.2 Das Ergebnis steht am Tagesordnungspunkt

Die OParl-`consultation` kennt **kein** Ergebnisfeld, nur `role` ("Vorberatung"/"Entscheidung"). Ohne weiteren Weg stünden zwei Stationen desselben Gremiums ununterscheidbar untereinander, während das RIS „vertagt" und „ungeändert beschlossen" ausweist.

Das Ergebnis steht am **agendaItem** (`result`), und das Roh-Meeting trägt `agendaItem` eingebettet: dieselbe Antwort, aus der `termin_map` schon den Termin zieht. `adapter_oparl.ergebnis_map` baut daraus die dritte Karte (**0 zusätzliche Requests**), `beratungsergebnisse.fuelle_ergebnisse` trägt sie additiv nach: stündlich beim Erfassen (`scrape_incremental.oparl_incremental`, ein Abruf, zwei Karten) und nachts über `beratungstermine.run`. Geschlüsselt wird ausschließlich über die **consultation-URL**, nie über die Meeting-URL: der Termin gilt für die ganze Sitzung, das Ergebnis für genau einen Tagesordnungspunkt.

Gefüllt wird nur, was leer ist; ein gefülltes Label bleibt auch bei abweichender Karte stehen. Das Label speist ohne Modellaufruf die Stufe `beratungsfolge` des Beschluss-Status (`beschluss_prompt.LABEL_ZU_ERGEBNIS`).

**Registry-Flag `ergebnis_am_top`.** Es steuert das Leer-Signal (`docs/alarme.md`): eine Kommune mit `True`, die trotz Tagesordnungen null Ergebnis-Referenzen liefert, ist kaputt. Eine OParl-Kommune ohne `result` trägt `False`, sonst alarmiert der Wächter jede Nacht.

**Der RIM-Dialekt schreibt anders**: ein Abstimmungssatz mit abschließendem Doppelpunkt (etwa „mehrheitlich gefasst:"). Der Doppelpunkt fällt weg, sonst wird nichts übersetzt; das Label erscheint roh in der Beratungsfolge und ergibt bewusst KEINE Status-Pille.


## 1.10 Ein Portal, dreißig Gemeinden: der Kommune-Split der Ämter

In Niedersachsen ist das die Ausnahme: drei Samtgemeinden, deren Mitgliedskommune aus dem Mandanten-Freitext fällt (§1, `SAMTGEMEINDEN` im Frontend). In Schleswig-Holstein ist es der **Normalfall**: viele Portale gehören einem **Amt**, das für ein bis drei Dutzend eigenständige Gemeinden zugleich veröffentlicht. Ein Portal-Slug, viele Kommunen. Daran hängt, ob eine Redakteurin eine Mitgliedsgemeinde im Explorer überhaupt filtern kann.

Als Feld steht die Zuordnung in **keiner** Quelle. Die Ableitungsarten, je nachdem, wo die Kommune im Text steckt:

| Familie | Wo die Gemeinde steht | Wie sie gelesen wird |
|---|---|---|
| **regisafe** | ausgeschrieben im Gremiumnamen: „… der Gemeinde X", „… der Stadt Y" | `doktypen.kommune_from_dienststelle` (`kommune_stil: dienststelle`) |
| **regisafe** | **Mandantennummer als Präfix**: „22 - Stadtvertretung Y" | Nummern-Karte in der Registry (`kommune_stil: nummer`) |
| **regisafe** | blanker Ortsname am Ende: „Gemeindevertretung X" | tokenweiser Suffix-Vergleich gegen die bekannten Gemeinden (`kommune_stil: suffix`) |
| **Session** (Amt Itzehoe-Land) | Mandanten-Spalte, aber **ohne Präfix**: „Bekdorf", „Drage" | ausdrückliche Mandanten-**Karte** in der Registry (`mandanten`, `doktypen.kommune_from_mandant`) |
| **Session** (Bersenbrück) | Mandant trägt sein Präfix selbst („Gemeinde Rieste") | greift von allein |
| **ALLRIS net** | im **Gremiumnamen**: „Gemeindevertretung der Gemeinde X" | `kommune_from_dienststelle` über das Gremium; die *Dienststelle* taugt nicht, sie ist durchgehend ein Fachbereich des Amtes |
| **more! rubin** (beide Sylt-Portale) | **Körperschaft** des Gremiums (`Koerperschaftsnummer` → `body`) | direkt aus dem API |
| **ALLRIS net** | Spalte **„Körperschaft"** oder **„Vertretung"** der Vorlagenliste, dazu der Gremiumname („… der Gemeinde X", blank „Gemeindevertretung X") | Spalte über `kommune_from_dienststelle(..., nur_mandant=True)`, Gremium über `kommune_aus_gremien` mit `kommune_namen` (Suffix); Amtseigenes fällt auf `kommune_default` |
| **ALLRIS classic** | blanker Ortsname am Ende („Gemeindevertretung X") | `doktypen.kommune_aus_suffix` mit `kommune_namen`; `amtseigen` für „… Grundschule X" |

Fünf Dinge, die man dem Code nicht ansieht:

1. **Eine Karte, keine Heuristik.** Die naheliegende Regel „blanker Wert = Gemeinde <Wert>" macht aus einer **Stadt** eine Gemeinde und aus dem „Schulverband Amt X" eine Kommune. Was nicht in der Karte steht (Zweck- und Schulverbände, das Amt selbst, ein neu hinzugekommener Mandant), gehört dem Amt und fällt auf die Portal-Stadt zurück. Eine falsche Kommune ist schlimmer als eine grobe (dieselbe Lehre wie in `s3index.heal_kommune`). Ohne Karte ist `kommune_from_mandant` zeichengleich `kommune_from_dienststelle`.
2. **Mit Mandantennummer taugt das Zeilenende nicht.** „17 - Konversionsausschuss" nennt gar keinen Ort, „22 - Sonderausschuss Masterplan" einen, der keiner ist: „Masterplan" wäre eine erfundene Gemeinde. Die Mandantennummer dagegen steht in jeder Zeile (und das Leerzeichen vor dem Bindestrich setzt nicht jedes Portal durchgehend: „10- Finanzausschuss X").
3. **Gegen Amtseigenes geschützt wird NUR im Suffix-Stil.** „Schulverbandsausschuss Amt X" und „Haupt- und Finanzausschuss Amt X" enden auf einem Gemeindenamen, gehören aber dem Amt (`_AMTSEIGEN_RE`). Wo die Quelle die Kommune ausdrücklich nennt oder über die Mandantennummer festlegt, ist diese Angabe stärker als ein Wort im Gremiumnamen; dort gilt der Schutz bewusst nicht.
4. **Verglichen wird tokenweise, der längste Treffer gewinnt.** Sonst fiele „Wester-X" auf „Oster-X" herein.
5. **Vorlage und Sitzung müssen dieselbe Regel erben.** Bei SessionNet wird die Karte an BEIDEN Stellen angewandt, sonst hieße dieselbe Kommune an der Sitzung „Bekdorf" und an der Vorlage „Gemeinde Bekdorf", und ein Mandant, der gar keine Kommune ist, stünde an der Sitzung als Kommune-Facette, während er an der Vorlage aufs Amt fällt.

Bei ALLRIS net kennt erst das **Detail** das Gremium (die Beratungsfolge auf `vo020`, nicht die Trefferliste): `list_vorlagen` setzt die Kommune aufs Amt, `fetch` zieht sie nach, `html_vorlagen_incremental` merged sie.

Die Mitgliedsgemeinden eines Amtes sind Kommune-Facetten ihres Portals: kein eigener Slug, kein eigener Scrape, sie kommen über den Split herein, so wie Alfhausen über Bersenbrück.

## 1.11 Gleichnamige Gremien: der Namens-Join reicht in Ämtern nicht (offen)

In einer einzelnen Kommune ist der Gremiumsname eindeutig. In einem Amt mit vielen Gemeinden ist er es nicht: jede Gemeindevertretung heißt „Gemeindevertretung", jeder Rechnungsprüfungsausschuss heißt so.

**Das ist kein „keine Treffer"-Problem, sondern ein Falschtreffer-Problem.** Die Mitglieder-Seitenspalte der Sitzungsseite sucht ihr Gremium über einen **Namens-Join** zwischen `sitzungen.json` und `gremien.json`. In einem Amt zeigt sie damit die **Mitglieder einer fremden Gemeinde**, nicht etwa gar nichts, und ohne dass irgendwo etwas rot wird.

Die Datenseite ist gebaut: **beide Speisewege tragen `kommune` an der Sitzung** (Dokumenten-Pass und Kalender-Pass, nach derselben Regel aus §1.10). **Offen ist die Frontend-Seite:** der Join gehört auf **(Gremiumsname + Kommune)** statt auf den Namen allein. Solange das nicht umgestellt ist, ist die Seitenspalte in Ämtern nicht verlässlich. `buildGremiumLookup` bevorzugt bei Namensgleichheit heute das besetzte Gremium; das löst den Fall zweier gleichnamiger Gremien, von denen eines leer ist, diesen hier nicht: in einem Amt sind alle gleichnamigen Gremien besetzt.

## 2. Was je Adapter erfasst wird (und was nicht)

| | Vorlage | Anlagen | Beratungsfolge | Protokoll | **Protokollauszug** | Beschlussübersicht | Tagesordnung | Einladung |
|---|---|---|---|---|---|---|---|---|
| **OParl** (ab Werk keine Kommune) | ✅ `mainFile` | ✅ `auxiliaryFile` | ✅ `consultation` (Termin s. §1.9) | ✅ results+verbatim | ✅ `agendaItem.resolutionFile` (s. §2.1) | ❌ **Lücke** | — | ✅ `invitation` |
| **Session** | ✅ | ✅ Einzelanlagen | ✅ `vo0053` | ✅ | ✅ „Auszug Protokoll …" in `do0040` | ✅ | ✅ | ✅ |
| **ALLRIS classic** (LKOS) | ✅ `vo020_r` | ✅ `___tmp`-Links | ✅ | ✅ | — (Quelle hat keine) | ✅ | ✅ | ✅ |
| **regisafe** (ab Werk keine Kommune) | ✅ je TOP | ✅ | ✅ aus dem Vorlagen-PDF, wo das Portal sie druckt | ✅ Niederschrift | ✅ je TOP, wo das Portal sie anhängt (s. u.) | ❌ | ❌ (in Bekanntmachung) | ✅ Bekanntmachung |
| **more! rubin** (5 Portale) | ✅ `documentUrl` | ✅ `attachments` | ✅ `consultations` **mit Status** | ✅ Typ-Id 8 (Papenburg: nicht öffentlich) | ✅ Typ-Id 5 + 6 (s. u.) | ❌ **Lücke** | ✅ `agenda_items` | ✅ „Bekanntmachung" (Typ-Id 1) |
| **ALLRIS net** (ab Werk keine Kommune) | ✅ `vo020` | ✅ `vo020` | ✅ `vo020` | ✅ Niederschrift | — (nicht beobachtet) | — (nicht beobachtet) | ✅ `parse_tops` | ✅ „Bekanntmachung" |
| **Bürgerforen** | — | — | — | ✅ nur Protokoll-PDFs | — | — | — | — |

**more! rubin klassifiziert über die TYP-ID, nicht über das Label.** Die Labels sind Freitext und wechseln je Mandant („Beschlusstext (…)", „Öffentliches Protokoll der …"); die Typ-Ids sind Stammdaten der Software und über die Portale identisch: 1 = Bekanntmachung (`einladung`), 8 = Niederschrift (`protokoll`), **5 („Beschluss") und 6 („Auszug") = beide `protokollauszug`**. Dass 5 wirklich ein Auszug ist und nicht ein abgedruckter Beschlussvorschlag, wurde am **Inhalt** gegengeprüft, nicht am Namen: die PDFs beginnen wörtlich mit „Auszug aus der Niederschrift über die 9. Sitzung …" bzw. „Auszug aus dem Protokoll über die 25. Sitzung …". Die Typen 4, 13 und 14 hängen am TOP nur mit, sie gehören der **Vorlage**, nicht der Sitzung.

**ALLRIS net biegt die „Bekanntmachung" adapter-lokal auf `einladung`.** Sie ist die amtliche Ankündigung genau dieser Sitzung samt Tagesordnung, also funktional die Ladung. `doktypen.classify_doktyp` kennt das Wort nicht und gäbe „sonstige" zurück; umgebogen wird es **im Adapter und nicht dort**, weil eine „Öffentliche Bekanntmachung" anderswo die Auslegung eines Bebauungsplans ist. Gelesen werden dabei ALLE `doc<N>.pdf`-Links der `to010`-Seite, nicht nur die der Kopfspalte; die Tagesordnung hängt ihre Beschlusstexte an die TOP-Zeilen.

**Manche regisafe-Portale hängen nach Freigabe der Niederschrift an JEDEN TOP einen `Sitzungsniederschriftsauszug`.** In der Quelle heißt so ein Dokument bloß „Niederschriftsauszug", ohne Vorlagennummer, ohne Betreff, in jeder Sitzung gleich; `protokollauszug.vorlage_fuer_auszug` fände seine Vorlage damit nie. Beides steht aber im selben `top-item`, und der Adapter baut daraus ein sprechendes Label (TOP-Nummer + Betreff + Vorlagennummer), dieselbe Mechanik wie `adapter_oparl.auszug_docs` bei RIM. Doktyp, Öffentlichkeit und Protokoll-Status bleiben dabei am **rohen** Button-Label hängen: TOP-Betreffe enthalten Wörter wie „Nicht-Öffentlichkeit" oder „Entwurf", die als Aussage über das Dokument schlicht falsch wären.

**Tagesordnungen künftiger Sitzungen:** Zusätzlich zu den PDFs erfasst der Kalender-Job `scrape_sitzungskalender.py` die **gegliederte Tagesordnung** je künftiger Sitzung (Feld `tops[]` in `sitzungen.json`). Der Weg je Familie:

| Familie | Kalender künftiger Sitzungen | Tagesordnung | Vorlagen-Verknüpfung |
|---|---|---|---|
| **OParl** | Meeting-Liste (künftige Termine sind drin) | `agendaItem` im Meeting-JSON, kein Zusatzrequest | cc-eGov **nur über den Betreff**, denn dieser Dialekt liefert am TOP weder `consultation` noch Vorlagennummer; RIM über `consultation`→`paper` |
| **Session** | `si0040.asp?__cjahr=&__cmonat=` je Monat; die `ksinr` steht im `yvcs.asp?key=`-Exportlink, künftige Termine tragen **keinen** `si0057`-Link | `si0057.asp?__ksinr=` | `__kvonr` des `vo0050`-Links |
| **ALLRIS classic** | **vCalendar-Export** `si010_r.asp?kaldatvonbis=…&selfAction=Inhalte exportieren`; `UID:ALLRIS-Sitzung-<n>` IST der SILFDNR. `si018_r` reicht nur bis Monatsende und trägt für künftige Sitzungen keinen Link. **Der `SUMMARY` des Exports ist der Sitzungs-BETREFF („Sitzung des Ausschusses für …"), nicht der Gremiumsname**; `_weg_allris` nimmt den Namen deshalb aus dem to010-Kopf, den es für die TOPs ohnehin lädt (`AL.kopf_und_tops`). Ohne das überschreiben Kalender- und Dokumenten-Job den Eintrag im Wechsel, und das Mitglieder-Popover der Sitzungsseite flackert (nur der to010-Name trifft ein Gremium in `gremien.json`). | `to010_r.asp?SILFDNR=` | `VOLFDNR` des `vo020_r`-Links |
| **regisafe** | `loadSessions` (fenstert schon bis heute+400) | Sitzungsdetail `?sitzungId=` | `schriftgutId` des SV-Buttons |
| **more! rubin** | `?id=calendar&action=get&from=&to=&view=list`, **ein** Request trägt das ganze Fenster | Sitzungsdetail `?id=meetings&action=get` (ein Abruf je Sitzung) | `submission_id` am `agenda_item` |
| **ALLRIS net** | `si010`-AJAX, **eine** Antwort trägt das ganze Fenster (keine Blätterung); Uhrzeit und Ort stehen NUR hier | `to010`, wird ohnehin je Sitzung geladen (nur dort steht der Gremiumsname im Nominativ) und in einen Lauf-Cache gelegt, `list_tops` kostet danach nichts mehr | `vo020`-Link der TOP-Zeile; eine Vorlagennummer **ohne** Link bleibt Nummer und wird von `top_verknuepfung` aufgelöst |

Jede Familie hat eine eigene „noch keine Tagesordnung"-Markerseite mit HTTP 200 (ALLRIS „Keine Information verfügbar", Session „Fehlercode: 1104", regisafe „Tagesordnungspunkte noch nicht vorhanden"; OParl liefert stattdessen ein Meeting ohne `agendaItem`-Key). Alle gelten als Normalfall, nicht als Fehler: die Sitzung kommt trotzdem in den Index, mit **leerer** `tops`-Liste. Der Unterschied zwischen „nachgesehen, nichts gefunden" (leere Liste) und „nie nachgesehen" (Feld fehlt) trägt den Merge in `s3sitzungen`. Schema der TOPs je Familie: [b-recon-tops.md](b-recon-tops.md).

**Wann eine Tagesordnung erscheint, und warum „0 TOPs" fast immer richtig ist.** Kein RIS veröffentlicht die Tagesordnung mit dem Termin, sondern erst mit der **Ladung**, typisch ein bis zwei Wochen vor der Sitzung (OParl kippt dabei `meetingState` von `terminiert` auf `eingeladen`). Ein 90-Tage-Fenster enthält deshalb strukturell überwiegend Sitzungen ohne Tagesordnung, und in der Sommerpause praktisch nur solche. **Das ist kein Fehler und kein Grund, Parser zu suchen**; die Familien sind je an einer echten Sitzung MIT freigegebener Tagesordnung gegengeprüft (etwa Kreistag lkos mit 56 TOPs). Der Wächter `top_luecken.py` bleibt für die erste Tagesordnung im Live-Index stehen.

**Landkreis Osnabrück, strukturelle Grenze:** Nur Fachausschüsse und Kreistag veröffentlichen überhaupt eine öffentliche Tagesordnung. Kreisausschuss (tagt in Niedersachsen nichtöffentlich), Aufsichtsräte, Verwaltungsräte, Kuratorien und Gesellschafterversammlungen liefern dauerhaft „Keine Information verfügbar"; ein großer Teil der lkos-Termine wird also nie TOPs tragen.

Nichtöffentliche TOPs zeigt real nur ALLRIS (maskiert, Betreff wörtlich „(nichtöffentlich)", Präfix „N"). regisafe trägt gar keine Öffentlichkeits-Markierung → `oeffentlich` bleibt dort `null`.

Doktyp-Lücken: OParl kennt keine eigene Beschlussübersicht; regisafe typisiert Vorlagen nicht (alles „Sitzungsvorlage") und packt die Tagesordnung in die Bekanntmachung.

**Endpunkte im Detail:**
- **OParl:** `paper(s)`/`meeting(s)`/`person(s)`/`organization(s)`, paginiert, von der letzten Seite rückwärts.
- **Session:** `do0040.asp?smcadat=<JDN>` (alle freigegebenen Dokumente ab Datum, ein Request = ganzes Fenster) → `vo0050.asp` → `vo0053.asp` (Beratungsfolge) → `getfile.asp?id=…&type=do`.
- **ALLRIS classic:** `si018_r.asp` (rollendes ~12-Monats-Fenster mit vollen ISO-Daten, ein Request) → `to010_r.asp?SILFDNR=` (TOPs + Sitzungs-PDFs) → `vo020_r.asp?VOLFDNR=` (Vorlagenart/Federführung/Beratungsfolge) → `do027.asp?DOLFDNR=…&options=64` (302 auf ein `___tmp`-PDF).
- **regisafe:** `…?_RisSitzung_resource=loadSessions&…&viewMode=year` (JSON) → Sitzungsdetail (`?sitzungId=`) → `…resource=singleDocument&…schriftgutId=<id>` (PDF; `schriftgutId` = stabile Doc-ID). Bündel-Buttons (`topDocument`/`wholeDocument`) werden übersprungen.
- **more! rubin:** alles über `/api.php` (s. §1): `submissions&action=search` (multipart-POST, Blätterung über `entry`) → `submissions&action=get` → fertige `documentUrl` am Objekt. Kein Token, kein Cookie, kein URL-Bau.
- **ALLRIS net:** `vo040?BEGINN=&ENDE=` über die Wicket-AJAX-URL (Datums-Bisektion, s. §1) → `vo020?VOLFDNR=` (Dokumente + Beratungsfolge) → `doc<N>.pdf`; Sitzungen über `si010?BEGINN=&ENDE=` → `to010?SILFDNR=`; Personen über `gr010` → `gr020` → `kp020`.
- **Bürgerforen:** 8 Forumsseiten, Protokoll-PDFs direkt im HTML.

### 2.1 Protokollauszüge: das Protokoll EINES Punktes, Wochen vorher

Ein Protokollauszug ist der Protokollabschnitt eines Tagesordnungspunkts bzw. einer Vorlage: Beratungsverlauf, Beschlusstext, Abstimmungsergebnis. Er erscheint deutlich vor der vollständigen Niederschrift und ist in manchen Familien die **einzige** Protokollquelle. Kanonischer Doktyp `protokollauszug` (`doktypen._AUSZUG_RE`); die Regel schlägt als einzige den Marker-Vorrang, weil Bersenbrück seinen Auszügen denselben Marker `PRO` anhängt wie der Niederschrift.

| Familie | Fundort | Beschriftung in der Quelle | Zuordnung zur Vorlage |
|---|---|---|---|
| **OParl cc-eGov** | `agendaItem.resolutionFile`, eingebettet im Meeting-JSON (kein Zusatzrequest) | `name` = „Sammeldokument öffentlich", `fileName` = `<datum>  TOP 2 SAO.pdf`; der Inhalt ist wörtlich mit „P R O T O K O L L A U S Z U G" überschrieben | Vorlagennummer steht im KOPF des Textes („TOP 2.1. <Betreff> VO/<jahr>/<nr>") |
| **OParl RIM** | dito | `name` = „Beschlusstext (<Betreff>)", Inhalt: der Beschlusswortlaut samt Abstimmungsergebnis | **keine Nummer, nirgends** → über den Betreff, den `adapter_oparl.auszug_docs` ins Label schreibt |
| **Session** | eigene Dokument-Kachel der `do0040`-Zeile | „Auszug Protokoll TOP 4", „Protokollauszug - TOP 09", Marker `PRO` | über den Text |
| **more! rubin** (5) | `documents` der Sitzung UND `agenda_items[].documents` | Typ-Id **5** („Beschluss") und **6** („Auszug"); die Labels sind Freitext („Beschlusstext (…)", „Beschluss von TOP 6 …"), klassifiziert wird über die **Typ-Id** | `vorlagennummer` des `agenda_item` (die submission-Id), als `vorlage_source_id` am Dokument in `sitzungen.json` |
| **regisafe** (wo angehängt) | `top-item` des einzelnen Tagesordnungspunkts | `data-type` `Sitzungsniederschriftsauszug`, Label bloß „Niederschriftsauszug" | über TOP-Nummer, Betreff und Vorlagennummer desselben `top-item` (Label wird dafür neu gebaut) |
| **ALLRIS classic**, **ALLRIS net**, übrige **regisafe**-Portale | — | keine Auszüge beobachtet (lkos hat nur „Protokoll gesamt") | — |

Warum das zählt: Manche Portale veröffentlichen kaum ein vollständiges Protokoll (ein OParl-Portal führte in über hundert Meetings ein einziges `resultsProtocol`); für ihre Ausschüsse ist der Auszug die Beschlussquelle. lkos und viele Session-Kommunen haben in der Quelle keine Auszüge.

**Zuordnung zur Vorlage:** Zwei Regeln verhindern Mehrdeutigkeit (s. `protokollauszug._nummer_muster` und `_nummern_treffer`): die Nummer ist **beidseitig** verankert (manche Portale nummerieren ohne Präfix, `2/2026` träfe sonst in `32/2026`), und eine echte **Schachtelung** ist keine Mehrdeutigkeit (`BV-60/2025` ist Präfix von `BV-60/2025 1. Erg.`, die längere gewinnt). Auszüge ohne Nummer im Label laufen über den Textkopf (cc-eGov) bzw. den Betreff (RIM).

**Was mit ihnen passiert:** GCS wie jedes Sitzungsdokument (`<slug>/sitzungen/<sitzung>/protokollauszug_<docid>.pdf`), Text-Sidecar und Volltextsuche automatisch (`build_fulltext_db` enumeriert den Bucket), eigene Filterpille „Protokollauszug" im Explorer, Auswertung als Fundstelle für Kurzzusammenfassung und Beschluss-Status (`protokollauszug.vorlage_fuer_auszug`, **ohne** Segmentierung, das Dokument IST der Abschnitt). **Nicht** im Heute-Feed und **kein** Abo-Kandidat: eine große Ratssitzung bringt Dutzende gleich aussehende Einträge an einem Tag, und inhaltlich ist der Auszug die Vorlage plus ihr Ergebnis.

## 3. Late Publication: vier Strategien, je nach Sortierung der Quelle

Protokolle erscheinen Wochen bis Monate nach der Sitzung. Wie sie eingefangen werden, hängt davon ab, wonach die Quelle sortiert:

- **Session** sortiert nach *Freigabedatum* → ein spät veröffentlichtes Protokoll taucht am Release-Tag wieder im 60-Tage-Fenster auf. Keine Worklist nötig.
- **OParl** sortiert nach Termin, und die Files tragen kein Freigabedatum → **`pending_protocols`-Worklist** (je Kommune eine eigene Datei `<slug>/pending_protocols.json`): Sitzungen ohne Protokoll werden über das 60-Tage-Fenster hinaus nachgepollt, bis das Protokoll erscheint (`reconcile`→resolve) oder die Sitzung nach 120 Tagen `expire`t. Neu aufgenommen werden nur Sitzungen bis `VERFOLGUNG_MAX_TAGE` (derselbe Wert wie der `expire`-Horizont, Kopplungstest), damit ein weites Fenster keine Alt-Sitzungen in die Worklist legt.
- **more! rubin** sagt es direkt: `niederschrift_status` steht schon am Kalender-Objekt, und die Dokumente tragen ein echtes `documentDate`/`origin_created_at` (`SITZUNGSDOK_HAT_FREIGABEDATUM = True`). Diese Quelle bräuchte die `pending_protocols`-Worklist gar nicht; sie beantwortet die Frage, die die Worklist stellt, in derselben Antwort.
- **ALLRIS net** sortiert seinen `si010`-Kalender nach **Sitzungstermin**, nicht nach Freigabe: hier rutscht nichts nach. Was beim Zusehen keine Niederschrift hatte, bekommt sie später, ohne dass der Kalender es anzeigt. Kleine Gemeinden tagen quartalsweise, und die Niederschrift wird mit ihrer Genehmigung in der Folgesitzung veröffentlicht; die Veröffentlichung läuft deshalb bis rund Tag 90 hoch. Die generischen 60 Tage verfehlen einen guten Teil davon endgültig, `PROTO_HORIZON_DAYS = 120` deckt die Rampe samt einem Monat Reserve.
- **ALLRIS classic / regisafe** listen je Sitzung; die Sitzungsdokumente tragen **kein Freigabedatum**. Erfassung über das `PROTO_LOOKBACK_DAYS`-Fenster, GCS-Idempotenz dedupt. Für den Zwei-Stufen-Alarm fällt die Recency-Prüfung deshalb auf das **Sitzungsdatum** zurück, sonst könnten diese Familien nie alarmieren.

  **ALLRIS reicht nach vorn:** `list_sitzungsdokumente` fenstert `[heute-PROTO_LOOKBACK_DAYS .. heute+VORLAGE_HORIZON_DAYS]`, nicht nur bis heute. ALLRIS veröffentlicht Einladung und Tagesordnung Wochen VOR der Sitzung; ein Fenster bis heute fing sie erst nach dem Termin ein. Kosten: praktisch nichts. `si018_r` führt eine künftige Sitzung erst mit to010-Link, wenn ihre Tagesordnung freigegeben ist, und `parse_sitzungen` nimmt nur verlinkte Zeilen; das Fenster holt also genau die künftigen Sitzungen, die Dokumente haben.

  **Der Vorlauf kommt aus dem vCalendar-Export, nicht aus `si018_r`.** Die 60 Tage oben sind nur ein Filter: `list_sitzungen` fragt `si018_r.asp` ohne Datumsparameter ab, und diese Übersicht reicht nach vorn nur bis zum **Ende des laufenden Monats**; zusätzlich fehlt Zeilen ohne freigegebene TO der to010-Link. `_vorlauf_sitzungen` legt deshalb die künftigen Sitzungen des Exports dazu, Fenster `SITZUNGSDOK_VORLAUF_TAGE = 30`, dedupliziert über die SILFDNR. Das kostet je Stundenlauf einige Sekunden; 30 Tage decken die typische Ladungsfrist von ein bis zwei Wochen mit Reserve. **Ein Ausfall des Exports wirft nicht**: der Vorlauf ist eine Zugabe, der Rückblick-Pass läuft weiter; der Kalender-Job zieht denselben Export dreimal täglich und alarmiert über seinen eigenen Deadman.

  Bezahlt wird dafür Leerlauf: ein guter Teil der Sitzungen im Vorlauf sind Aufsichtsräte, Verwaltungsräte und Kuratorien, die **nie** eine öffentliche Tagesordnung bekommen. Ein Namensfilter oder eine Merkliste dauerhaft leerer SILFDNRs spart ihn ein, ist aber nicht gebaut. Künftige Sitzungsdokumente lösen **keinen** Alarm aus: `_recent` verlangt ein Datum in der Vergangenheit, und `tagesordnung`/`einladung` sind ohnehin keine Alarm-Doktypen.

  Der Fallback ist **adapter-gesteuert**, nicht global: `_alert_recency_date(doc, sitzung, fallback)` bekommt ihn nur, wenn der Adapter `SITZUNGSDOK_HAT_FREIGABEDATUM = False` deklariert (ALLRIS, regisafe). Wichtig, weil auch Session gelegentlich `freigabedatum=None` liefert (bei fehlender Detail-Liste): ein globaler Fallback würde dort neue Alarm-Mails auslösen, die es vorher nicht gab.

  **Bekannte Grenze:** Weil der Anker das Sitzungsdatum ist, alarmieren ALLRIS/regisafe nur bei Protokollen, die innerhalb von `ALERT_MAX_AGE_DAYS` (10) nach der Sitzung erscheinen. Typische Spät-Protokolle (Wochen bis Monate später) lösen dort **keinen** Alarm aus; erfasst werden sie trotzdem. Sauber lösen ließe sich das nur mit einer Worklist wie bei OParl (`pending_protocols`, Anker = Fund-Übergang statt Datum).

## 4. Zeitfenster und Env-Vars

| Env | Default | Wirkung |
|---|---|---|
| `LOOKBACK_DAYS` | 30 | Vorlagen-Rückfenster, alle Adapter |
| `PROTO_LOOKBACK_DAYS` | 60 | Protokoll-Fenster für Session, OParl, ALLRIS, regisafe |
| `ALLRISNET_PROTO_HORIZON_DAYS` | 120 | Protokoll-Horizont ALLRIS net, s. §3 |
| `REGISAFE_BERATUNG_TIMEOUT` | 30 | harter Kill des pdfminer-Subprozesses für die regisafe-Beratungsfolge aus dem Vorlagen-PDF (§1) |
| `ALERT_MAX_AGE_DAYS` | 10 | Alarm nur für kürzlich freigegebene Docs |
| `ALERT_SUPPRESS` | `1` = aus | harter Alarm-Kill am Chokepoint `_fire_stage_alerts` (alle Pfade); bei lokalen manuellen Backfills setzen |
| `OCR_MAX_ALTER_TAGE` / `SUMMARY_MAX_ALTER_TAGE` | 0 = aus | rollierende Alters-Bremse für OCR bzw. Kurzzusammenfassungen; ohne bekanntes Datum wird verarbeitet. Muss dauerhaft am Job hängen, sonst holt der Stundenlauf ein ausgelassenes Archiv still nach |
| `WORKERS` | 6 | Parallelität (regisafe intern auf 2 gekappt) |
| `RATSMONITOR_USER_AGENT` | `RatsMonitorBot/1.0` | User-Agent aller Abrufe; das Produkt-Token davor (bis zum ersten `/`) wählt die Gruppe in der robots.txt. Wer betreibt, ergänzt eine Kontakt-URL, etwa `RatsMonitorBot/1.0 (+https://example.org/bot)` |
| pending expire | 120 Tage | Konstante in `pending_protocols.py`, keine Env |
| `KALENDER_VORLAUF_TAGE` | 90 | Vorlauffenster des Kalender-Jobs (`scrape_sitzungskalender.py`, 3× täglich) |

**CLI des stündlichen Laufs:** `--dry-run`, `--slug <slug>` (mehrfach), `--only-new` (alle Slugs außer `scrape_incremental._LEGACY_SLUGS`), `--no-summaries` (spart OpenAI-Kosten beim Backfill). Unbekannter Slug = harter Fehler mit Liste der gültigen Slugs.

Adapter-eigene Konstanten, die keine Env sind, aber beim Betreiben zählen: `adapter_session.TIMEOUT_DEFAULT` (60 s; Wilhelmshaven und Amt Itzehoe-Land stehen per Registry auf 180), `adapter_session.MANDANTEN_MAX` (40), `adapter_regisafe.PERSONEN_DELTA`/`PERSONEN_MAX_SEITEN` (100 / 30, s. §6) und `adapter_allrisnet` mit 2 Workern und ≥ 0,5 s Pause.

Erfasst ist etwa das **letzte Jahr**; mittelfristig soll das komplette 12-Jahres-Archiv rein. Vor einem Lauf mit weitem Fenster: `ALERT_SUPPRESS=1`, Alters-Bremsen am Job prüfen, nach dem Lauf `verify_backfill.py`. Archivtiefe der Quellen: Bad Essen, Fürstenau und Bramsche reichen bis 2000 zurück, Neuenkirchen nur bis 2018. **Achtung LKOS:** `si018_r.asp` liefert nur ein rollendes ~12-Monats-Fenster; für einen Archiv-Backfill braucht es dort Jahres-Parameter (`__cjahr`/`__cmonat`/`__canz`) oder die Kalender-Druckansicht.

## 5. robots.txt und Gates

- **robots.txt wird vor jedem Abruf geprüft** (`robots_txt.py`). `scrape_vorlagen.make_session` hängt die Prüfung an jede Session; jeder Adapter holt seine Session dort. Ausgelegt wird nach RFC 9309: die Gruppe unseres Produkt-Tokens, sonst die `*`-Gruppe, sonst ist alles erlaubt, außer die Datei sperrt Googlebot oder Bingbot für den Pfad (Geist der Datei: wer „alle gängigen Bots“ namentlich aufzählt, meint jeden Crawler; `robots_txt.STELLVERTRETER`); die längste passende Regel gewinnt, bei Gleichstand `Allow`; `*` und `$` werden ausgewertet, Pfad und Query zählen. Status: 200 heißt Regeln lesen (eine Prüfseite statt robots.txt heißt verboten), 404, 410 und übrige 4xx heißen erlaubt, 401 und 403 verboten, 408, 429, 5xx und Netzfehler verboten. Ein Ergebnis gilt 24 Stunden, ein Fehler (auch 408 und 429) nur 10 Minuten. Gelesen wird als UTF-8, ein führendes BOM fällt weg. Ein `Crawl-delay` setzt den Mindestabstand des Hosts (`takt.setze`).
- **Ein verbotener Pfad wirft `RobotsVerboten`, bevor der Request rausgeht.** Weiterleitungen laufen durch dieselbe Prüfung, ein Redirect auf einen verbotenen Pfad scheitert also auch. Im Log steht je Host eine Zeile `[robots] VERBOTEN <host> <pfad>`. Weil manche Adapter Nebenwege still überspringen, merkt sich `robots_txt` jeden Treffer; `robots_txt.pruefen(stadt)` wirft nach jeder Kommune, wenn einer dabei war (Stundenlauf, Kalender-Job, Personen-Lauf, Beratungsfolge). Ein stiller Teilausfall wird so ein roter Lauf.
- **Dokument-Downloads** in `build_fulltext_db.py`, `build_markup.py` und `ocr_backfill.py` lesen aus dem eigenen Bucket; zeigt eine URL doch auf ein Portal, lädt `dokument_abruf.laden` sie über `make_session`, also mit ehrlichem User-Agent und robots.txt-Prüfung auch für Redirect-Ziele. `test_http_konvention.py` hält fest, dass kein Modul am Wächter vorbei abruft und kein Browser-User-Agent im Code steht.
- **Neues Portal:** erst `python3 robots_befund.py --url <basis>` (holt nur die robots.txt und wertet die Pfade aus, die der Adapter nutzt), dann eintragen. Der Gesamtbefund aller eingetragenen Portale steht in [robots-befund.md](robots-befund.md) und wird mit `python3 robots_befund.py` neu erzeugt.
- **Gates werden erkannt, nicht gelöst** (`gate.py`). Eine Prüfseite (Proof-of-Work, Browser-Verifizierung, Captcha, WAF-Seite) antwortet meist mit HTTP 200; ungeprüft käme sie als „null Zeilen" beim Parser an. Der Response-Hook markiert die Session, schickt den Alarm (`notify_captcha`) und wirft `GateBlockiert`, ohne zweiten Versuch.
- **`_fail_if_gate_blocked`:** Ein Lauf, dessen Adapter die Ausnahme geschluckt hat, liefert 0 Treffer *ohne* Exception. Ohne diese Prüfung würde der Deadman trotzdem Erfolg pingen. Deshalb wird geworfen.
- **Rate-Limits:** Session: 0,20 s / 8 Worker. OParl: 0,25 s. ALLRIS classic: 0,25 s / 4 Worker. regisafe: 0,5 s / 2 Worker. **more! rubin: 0,30 s / 0,20 s PDF / 4 Worker.** **ALLRIS net: ≥ 0,5 s (Pausen 0,6 s bzw. 0,8 s vor PDFs) / 2 Worker**, kein Massendownload. Darüber liegt der Takt je Host (`takt.py`), den ein `Crawl-delay` anhebt.
- **Fehler-Isolation:** Vorlagen- und Protokoll-Pass laufen je Kommune in getrennten Fehler-Domänen (`_run_passes`).

## 6. Bilder / Fotos: HTML-Parsing, nicht API

Fotos kommen **nie** aus einer API, sondern aus HTML-Detailseiten, und die Quelle ist je RIS eine andere:

- **OParl cc-eGov mit ALLRIS-Kiosk:** OParl liefert Struktur, Historie, Gender, Status und **Titel** (`title: [...]`), aber **kein Foto, keine Kontaktdaten und keine Partei**. Das alles steht auf der ALLRIS-Publickiosk-Seite `KP020?KPLFDNR=…`. Die `<img class="kpfoto">`-URL ist eine Wicket-Resource, die **nur in derselben HTTP-Session gilt** → Seite und Bild über eine gemeinsame `requests.Session`. Die **Partei** kommt aus der Spalte „Herkunft" der Mitgliedschaftstabelle (`_partei_aus_tabelle`): OParl kennt nur Fraktionen, und „ohne Fraktion" kann selbst eine Fraktions-Organisation sein. Drei Zeilenarten scheiden aus: solche mit gefüllter „bis"-Spalte (alte Partei), solche, deren Herkunft in der Tabelle **irgendwo auch als „Art der Mitarbeit"** vorkommt (dann trägt die Spalte eine Funktion, keine Partei), und **alles, was keine Partei ist** (`person_merge.normalisiere_partei`): die Spalte mischt Parteien mit Beiräten, Kirchen, Gewerkschaften, Amtsbezeichnungen, Schulvertretungen und Gruppen. Die Kiosk-Seite muss keine E-Mail-Adresse tragen und liefert für viele Personen das ALLRIS-Platzhalter-JPEG statt eines Portraits (Guard 4 unten); fehlt eine Angabe an der Quelle, gehört das in `paritaet.QUELLENGRENZEN`.
- **OParl RIM:** **kein Foto.** Kontaktdaten (`email`, `phone`) kommen direkt aus dem OParl-Personenobjekt. Der Anzeigename trägt eine Anrede („Herr …") und wird gestrippt.
- **Session-Kommunen:** Detailseite `pe0051.asp?__kpenr=<N>`, Foto als `im/pe<N>.jpg|png`. E-Mail/Telefon sind per CSS-`rtl`-Verschleierung geschützt und werden entschlüsselt (gilt auch für Fürstenau). Foto-Pflege schwankt stark: Bad Rothenfelde und Bad Essen haben Portraits, Bramsche, Fürstenau und Hilter praktisch keine.
- **LKOS (ALLRIS classic):** `kp041.asp` (Gesamtliste) → `kp020_r.asp?KPLFDNR=<n>`: statisches Foto `images/kp/kp<n>.jpg`, Telefon, HTML-entity-verschleierte E-Mail, **Mitgliedschaften mit „seit"-Datum** (echte Historie).
- **regisafe:** Foto über eine **tokenisierte Liferay-URL** (`/image/user_male_portrait?img_id=…&img_id_token=…`), gültig nur in derselben Session wie die Personenseite. E-Mail steckt ausschließlich im `personPortletEmail("account","host",…)`-Skriptaufruf und wird rekonstruiert. Personen ohne veröffentlichten Vornamen tragen den generischen `<title>` „Personen Detailseite" → der Name wird deshalb aus der sichtbaren Überschrift gelesen, nicht aus dem Titel.
  - **Die Personenübersicht ist GEBLÄTTERT.** Der Liferay-SearchContainer nimmt `_RisPerson_delta` (Einträge je Seite) und `_RisPerson_cur` (Seitenzahl, 1-basiert); ohne Schleife käme nur Seite 1 an. Zwei Abbrüche und ein Deckel: Schluss, sobald eine Seite **keine neue** Person mehr bringt (ignoriert ein Portal den `cur`-Parameter, liefert es sonst endlos dieselbe Seite); eine Seite mit weniger als `PERSONEN_DELTA` (100) Einträgen ist die letzte und spart den Leerabruf; `PERSONEN_MAX_SEITEN` (30) ist der harte Riegel dahinter, lieber eine unvollständige Liste als ein Lauf, der das Job-Budget aller Kommunen aufbraucht.
  - **Die Fraktion steht in einer Kachel, nicht in einer Überschrift.** Im Abschnitt „Gruppen und Fraktionen" steht der Name in einem `<p class="h3">` innerhalb einer `.rp-result`-Kachel. Eine Suche `find_next(h3..h6)` liefe aus dem Abschnitt heraus und griffe die nächste Überschrift der **Seite** („Partei", „Anschrift"). Gesucht wird deshalb nur **innerhalb** des Abschnitts; ist er leer, gibt es keine Fraktion, und `None` ist die richtige Antwort.
- **more! rubin (beide Sylt-Portale): es gibt gar keinen öffentlichen Personen-Endpunkt.** Die Mitglieder kommen ausschließlich aus dem Gremium (`committees&action=get`, dort nach Fraktion gruppiert): **kein Foto, keine Kontaktdaten, keine beendeten Mitgliedschaften**. Das ist die Datenlage der Quelle, kein Erfassungsfehler.
- **ALLRIS net:** `gr010` → `gr020` → `kp020`; `kp020` IST die ALLRIS-net-Kiosk-Seite, geparst von `adapter_oparl.parse_kiosk_person`. Die Bild-URL ist eine Wicket-Resource, die **nur in derselben HTTP-Session gilt**; Seite und Bild laufen deshalb über eine gemeinsame `requests.Session`.

Von Amtsportalen sollte man weder ein gefülltes Foto-Verzeichnis noch eine Kontaktspalte erwarten; manche verlinken überhaupt keine Personendetails (die `source_id` ist dann der sanitierte Name, s. die Regel für linklose Zeilen unten).

### 6.1 Fraktion bei den Session-Kommunen: Spalte, Überschrift oder gar nicht

Die Fraktion steht regulär in der Spalte **„Mitgliedschaft"** der `kp0040`-Mitgliedertabelle. Drei Lagen:

| Lage | Kommunen | Folge |
|---|---|---|
| Spalte gefüllt (Normalfall) | die übrigen | nichts zu tun |
| Spalte **immer leer**, Fraktion steht in der **Gruppen-Überschrift** | **Bohmte** | `parse_gremium_mitglieder` liest sie aus der Überschrift |
| Fraktion **nirgends** im RIS | **Hilter a.T.W.** | Registry-Flag `fraktionen_im_ris: False` |

- **Bohmte** füllt die Spalte in **keinem** seiner Gremien. Die Fraktion steht stattdessen als Zwischenüberschrift über dem Block („Mitglieder der CDU-Fraktion", „… der SPD-Fraktion", „… der Gruppe Grüne/UWG"). `adapter_session.parse_gremium_mitglieder` nimmt sie als **Rückfall**; **Vorrang hat immer die Spalte**: Melle hat beides, und dort widersprechen sie sich (Überschrift „Mitglied UWG e. V. Fraktion" vs. Spalte „UWG-Melle"). Überschriften, die nur eine **Rolle** benennen („Ratsvorsitzender", „Ausschussmitglieder", „Einzelratsmitglied", „Bürgermeister"), setzen die Fraktion bewusst auf `None` zurück, sonst erbte der Bürgermeister die Fraktion des Blocks über ihm. Wer danach ohne Fraktion bleibt (reine Ortsratsmitglieder, Bürgermeister, Elternvertreter, Einzelratsmitglied, Ratsvorsitzender), trägt im RIS wirklich keine.
- **Hilter** weist die Fraktion in keinem Gremium aus (auch die Überschriften tragen nur Rollen). Damit „unbekannt" nicht wie „ohne Fraktion" aussieht, trägt der Registry-Eintrag `fraktionen_im_ris: False`; abzufragen über `adapter_session.weist_fraktionen_aus(slug)` (Default `True`). **Wer eine weitere solche Kommune findet, setzt das Flag und ergänzt diese Tabelle.**
  - **Das Flag ist bis in die Oberfläche verdrahtet.** Der Weg: `scrape_stammdaten.weist_fraktionen_aus(slug)` ist der eine Dispatcher über alle RIS-Familien; er geht als **Parameter** in `s3gremien.build_for_slug/build_from_db` und `s3personen.build_from_db`; die Core-Module importieren bewusst keinen Adapter (Muster `SITZUNGSDOK_HAT_FREIGABEDATUM`). Die Artefakte tragen ihn additiv und nur im Ausnahmefall: `gremien.json` je Gremium `fraktionen_im_ris: false`, das Personenprofil `kommunen_ohne_fraktionen: ["Hilter a.T.W."]` (bewusst eine Liste, weil ein zusammengeführtes Profil anderswo sehr wohl eine Fraktion trägt). Fehlt das Feld, erscheint kein Hinweis; alte Stände bleiben gültig.
  - **Warum überhaupt ein Hinweis:** Das Gremien-Popover setzte über alle Hilteraner die Überschrift „Ohne Fraktion". Das ist keine Lücke, sondern eine **falsche positive Aussage** über Menschen. Sie heißt dort jetzt „Mitglieder", darüber steht „Das Ratsinformationssystem dieser Kommune führt keine Fraktionen." Im Dossier erklärt eine Notiz dieselbe Leerstelle.
  - **Der Hinweis hängt NIE an der Beobachtung „hier steht nichts"**, immer am Registry-Flag. Sonst träfe er Bürgermeister, Ortsratsmitglieder und beratende Mitglieder in Kommunen, die Fraktionen sehr wohl führen, und Bohmte, wo die Angabe aus den Gruppen-Überschriften kommt. Tests: `test_s3gremien_fraktionen.py`, `test_personen_ohne_fraktionen.py`, `test_fraktionen_verdrahtung.py`, `test_fraktionen_artefakte.py`, `lib/gremien.test.ts`, `lib/personen.test.ts`.
  - **Sichtbar wird der Hinweis erst nach dem nächsten Lauf des Wochen-Jobs** `ratsmonitor-personen` (er schreibt `gremien.json` und die Personenprofile). Das Frontend ist vorher schon deploybar und zeigt schlicht nichts.

**Mitgliederzeilen ohne Personenlink und die Tabelle „Mitgliedschaft beendet".** Manche Mitglieds-Zeilen tragen keinen `pe0051`-Link, und Ausgeschiedene stehen in einer zweiten Tabelle „Mitgliedschaft beendet:". Ein Parser, der nur verlinkte Zeilen liest und alles als amtierend nimmt, verliert die einen und liest die anderen falsch. Wie verbreitet das ist, schwankt je Portal:

| Portal | Zeilen | ohne Link | beendet |
|---|---:|---:|---:|
| melle | 562 | 57 | 99 |
| bramsche | 339 | 128 | 73 |
| badessen | 215 | 1 | 0 |
| georgsmarienhuette | 158 | 0 | 11 |
| bohmte | 124 | 0 | 0 |
| fuerstenau | 121 | 19 | 30 |
| glandorf | 112 | 11 | 14 |
| badlaer | 83 | 6 | 0 |
| bersenbrueck | 82 | 0 | 0 |
| belm | 78 | 0 | 0 |
| hilter | 71 | 5 | 5 |
| badrothenfelde | 60 | 5 | 8 |
| neuenkirchen | 49 | 1 | 1 |

- Erkannt wird eine Mitgliederzeile an **`td[data-label="Name"]`**, nicht am Link. Die Klasse der Namenszelle taugt dafür nicht: sie heißt `pename` bei einer Textzelle und `pelink` bei einer Linkzelle, und Bad Essen und Belm benutzen durchgehend `pelink`; ein Parser auf `pename` hätte diese Portale komplett geleert.
- Ohne `kpenr` ist die `source_id` der **sanitierte Name** (Schema wie bei regisafe). Die pe0051-Anreicherung entfällt für diese Zeilen: es gibt keine Detailseite, also **kein Foto und keine Kontaktdaten**.
- Beendete Zeilen werden **mit ihrem `bis` aus der Quelle** geschrieben, nicht weggeworfen, sonst fielen Ehemalige ganz aus dem Bestand, und `close_stale_mitgliedschaften` kann sie nicht schließen (der Cloud-Job baut die DB in jedem Lauf neu). Bei gleicher Rolle gewinnt immer die laufende Zeile.
- Nebenbefund, an derselben Spalte: **manche Portale schreiben in „Mitgliedschaft" ein AMT statt einer Fraktion** (Belm, Glandorf, Bad Rothenfelde, Melle). Daraus würde ein Chip „(Bürgermeister)". `adapter_session._fraktion_spalte` verwirft einen Wert, den `aemter.amt` als Amt erkennt, dieselbe Regel, die für die Block-Überschrift gilt.
- **Kein Parser-Problem** sind dagegen Personen ohne Fraktion in Bad Essen, Fürstenau und Glandorf: dort ist die Spalte gefüllt, und die Personen ohne Fraktion sind beratende Mitglieder, Ortsratsmitglieder, Verwaltung und Elternvertreter, Leute, die tatsächlich keiner Fraktion angehören.

**Foto-Cache** (`scrape_stammdaten.cache_foto`): Portraits werden nach GCS gespiegelt (`personen/foto/<slug>__<source_id>.<ext>`), kein Hotlinking, idempotent. Vier Platzhalter-Guards, weil jedes RIS anders lügt:
1. Dateiname beginnt mit `default` → gar nicht erst laden (etwa `default_m.svg`)
2. kein `image/*` (Content-Type + Magic Bytes) → verwerfen
3. SVG (Silhouette) → verwerfen
4. Inhalts-MD5 gegen bekannte Platzhalter (`47ae5392…`): das ALLRIS-„Leider noch kein Bild"-JPEG ist ein echtes 150×150-JPEG und **nur am Hash erkennbar**

**Gremien-Ableitung:** Session/OParl liefern eine echte Gremienliste. LKOS und regisafe haben keine → dort werden die Gremien aus den Mitgliedschaften der Personen abgeleitet (`_derive_gremium`, `source_id = sanitize(name)`).

Personen laufen nicht stündlich, sondern im wöchentlichen Job `ratsmonitor-personen` (`build_personen_all.py`) als Voll-Rebuild über `scrape_stammdaten.ALL_SLUGS` (alle eingetragenen Slugs; die Liste wird aus den Adapter-Registries gebaut, nicht als Literal gepflegt). Eine ausgefallene Kommune behält ihren letzten Stand (`stammdaten_stand.py`, bis 56 Tage), der Rest wird geschrieben, und der Deadman bekommt sofort `/fail`; geschrieben wird nur dann nicht, wenn eine ausgefallene Kommune live Bestand, aber keinen frischen Stand hat (`docs/alarme.md`, „Ausgefallene Kommune im Personen-Job").

## 7. OCR: läuft fortlaufend, für alle Kommunen

Bild-Scans werden nicht vorab erkannt, sondern fallen in `build_fulltext_db` als **0-Byte-Text-Sidecar** an (`<slug>/text/<docid>.txt`, Status `ocr_pending`). `ocr_backfill.py` sammelt genau diese leeren Sidecars ein und löst sie per **Document AI** auf (Enterprise Document OCR, Processor `<processor-id>`, Region `eu`, max. 15 Seiten pro Aufruf).

Job `ratsmonitor-ocr`, Scheduler `30 8-18 * * *` (stündlich, 30 Min versetzt hinter dem Scraper), eigene Failure-Domain. Deadman pingt nur bei gesundem Lauf: entweder nichts zu tun, oder mindestens eine Doc-AI-Antwort. Kein `/fail`-Ping (6-h-Grace-Semantik). Die Slugs werden **dynamisch aus dem Index abgeleitet, es gibt keine Kommunen-Whitelist** → neue Kommunen laufen ohne Konfigurationsänderung mit (ab Einbau, kein Alt-Backfill).

Dazu reine Bild-PDFs ohne Textebene (Pläne, Luftbilder) in `ocr-blank.json`, ab 2 bestätigten Blanks dauerhaft (`BLANK_PERMANENT_AFTER`); PDFs über 40 MB in `ocr-zu-gross.json`.

## 8. Volltextsuche

Im FTS5-Index landen (a) Vorlagen + Anlagen aus `explorer.json` und (b) Sitzungsdokumente/Protokolle direkt aus `<slug>/sitzungen/`, angereichert aus `sitzungen.json`. **Bürgerforen-Protokolle sind nicht indexiert**: sie liegen unter `<slug>/buergerforen/` (Präfix aus `scrape_buergerforen.SLUG`) und werden von der Sitzungs-Enumeration nicht erfasst.

Suche läuft über den Cloud-Run-Service `ratsmonitor-search` (scale-to-zero, DB im RAM, ~0,3 s warm). Stündlich wird in-process appended, nachts um 3 baut `ratsmonitor-fulltext-rebuild` komplett neu.

## 9. Themen / Entitäten: Backfill, noch kein Cron

LLM-NER über Vorlagen, Anlagen und Protokolle mit **`gpt-6-luna`**, `reasoning_effort=medium` (Messung in `docs/zusammenfassungen.md`), Structured Outputs, Volltext auf 40k Zeichen gekappt.

⚠️ **Offen:** `build_entities` ist in **keine Pipeline gehookt**: kein Cloud-Run-Job, kein Scheduler, kein Deadman. Neue Dokumente bekommen keine Entitäten, solange niemand das CLI startet. Die UI-Einstiege stehen hinter dem Env-Flag `THEMEN_UI` (Default aus; Direkt-URLs auf `/themen` funktionieren trotzdem).

## 10. Kurzzusammenfassungen

Für **Anträge** und **Änderungsanträge**, **Beschlussvorlagen** und **Mitteilungsvorlagen** (Registry `summary_prompt.PROMPTS`, Stand `oss-v7-basis`; welche Art welchen Prompt bekommt und welche keinen: `docs/zusammenfassungen.md`, „Prompts je Vorlagenart“). Läuft stündlich im Scraper mit (`summarize.run(limit=25)`, eigene Failure-Domain, idempotent über `summaries.json`), kein separates Deployment. Mit `--no-summaries` abschaltbar (Backfill).

**Drei Prompts, nicht einer** (`summary_prompt.py`): je Akteursrolle ein eigener Text. Das ist keine Redundanz, sondern folgt aus der Quelle. Der Antrag-Prompt (`SUMMARY_PROMPT`, auch für Änderungsanträge über seine Sonderregel 4) macht in Satz 1 zwingend den **Antragsteller** (Fraktion/Gruppe) zum Akteur; eine Verwaltungsvorlage hat keinen solchen Urheber. Der Beschlussvorlagen-Prompt (auch für Mitteilungsvorlagen) setzt das **Beschlussorgan bzw. die Kommune** in Satz 1 (nie die Verwaltung, die beschließt politisch nichts) und ordnet die Verwaltungs-Urheberschaft nach Gebietskörperschaft zu. Dazu kommt `BESCHLUSS_PROTOKOLL_PROMPT` als zweite Dimension, sobald das Beratungsergebnis vorliegt (`PROMPTS_PROTOKOLL`, nur Beschlussvorlagen). Anfragen, Sammel- und Berichtsarten haben keinen Prompt und bekommen keine Kurzzusammenfassung. `PROMPT_VERSION` bleibt **ein** Tag für die gesamte Registry-Fassung; zusammen mit der `vorlagenart` des Records ist eindeutig, welcher Prompt-Text einen Eintrag erzeugt hat. **Ein Bump erzeugt aber nichts neu**, s. `docs/zusammenfassungen.md`.

**Der Rollentext ist regional.** Jeder Prompt trägt `{GEBIET}`, gefüllt aus der Slug-Karte `summary_prompt.GEBIETE` (vollständig, per Kopplungstest an die `CITIES`-Registries aller Adapter gebunden: eine neue Kommune fällt als roter Test auf, nicht als stille Fehlrolle). Ein unbekannter Slug bekommt nie den Text einer fremden Region, sondern „deiner Region".

**Beschlussvorlagen bekommen eine ZWEITE Zusammenfassung, sobald ihr Beratungsergebnis protokolliert ist** (`BESCHLUSS_PROTOKOLL_PROMPT`, zweite Registry `PROMPTS_PROTOKOLL`, Fallunterscheidung A–F). Aus „Der Rat soll beschließen" wird dann „Der Rat hat einstimmig beschlossen". Auslöser ist **der Protokolltext**, nicht das Feld `beratungen[].beschluss`, denn die Beratungsfolge friert beim Erst-Scrape ein und trägt das Ergebnis nie nach. `protokollauszug.py` schneidet den Tagesordnungspunkt zur Vorlagennummer aus dem Sitzungsprotokoll und pflegt `data/protokoll-index.json`; `build_summaries` hängt den Auszug als eigenen Block hinter den Vorlagen-Volltext.

Abdeckung je RIS-Familie:

| RIS | Protokollstruktur | Auszug findbar |
|---|---|---|
| OParl | „Zu 5.2 \<Betreff\> VO/\<jahr\>/\<nr\> … Beschluss: … Abstimmungsergebnis: …" | ja, sehr zuverlässig |
| ALLRIS classic (lkos) | „TOP 5 \<Betreff\> Vorlage: VO/2026/118 … Beschluss: … Abstimmungsergebnis: …" | ja |
| SOMACOS Session | Punkte als „1." „2." „3.", „TOP" nur im Fließtext | **teilweise**: nur wo die Vorlagennummer in den ersten 600 Zeichen eines „TOP"-Abschnitts steht (`KOPF_FENSTER`), sonst bewusst kein Auszug |
| regisafe | liefert keine Vollprotokolle zum Segmentieren | nein |

Ohne Protokolltext, aber mit einem Ergebnis-Label aus der Beratungsfolge (`ERGEBNIS_LABELS`, Allowlist) greift eine schwächere Stufe: der Kontextblock nennt das Ergebnis und verbietet dem Modell ausdrücklich, ein Abstimmungsergebnis zu erfinden.

**Einladungen laufen NICHT über diese Registry.** Sie tragen keine `vorlagenart` und hängen als Sitzungsdokumente an `sitzungen.json`; ihre Vorschau kommt aus einem eigenen Pass (`build_sitzungs_summaries.py`, Env `SITZUNGS_SUMMARY_FENSTER_TAGE=90`), s. `docs/zusammenfassungen.md` und `docs/infra.md`.

## 10.5 Mitgliedschafts-Historie: datiert nur bei wenigen Familien

Wer wann in einem Gremium saß, liefert nicht jedes RIS:

| Quelle | `von` | `bis` | rekonstruierbar |
|---|---|---|---|
| OParl | ja (`startDate`) | ja (`endDate`) | ja, oft Jahrzehnte zurück |
| ALLRIS net | ja (Spalte „seit") | ja (Spalte „bis") | ja |
| ALLRIS classic (lkos) | teilweise | nie (`adapter_allris` setzt `None`) | halb: Ausgeschiedene fehlen |
| SessionNet | nie | nur beendete Zeilen | nein |
| regisafe | nie | nie | nein |
| more! rubin | nie | nie | nein, die API kennt nur den Amtsstand |

`mitgliedschaften.wahlperiode` füllt **kein einziger** Adapter; OParl schreibt dort ausdrücklich `None`. Wahlperioden-Beschriftungen sind damit nirgends belegbar.

Für die undatierten Kommunen schreibt das Journal mit (`mitgliedschafts_historie.py`, je Wochenlauf ein Beobachtungs-Intervall). Es beginnt bei null: eine Rekonstruktion vor dem ersten Lauf gibt es dort nie. Das Warum steht in [personen-gremien.md](personen-gremien.md), die Schemata in [gcs-layout.md](gcs-layout.md).

Ungenutzte Quellen, falls jemand die Abdeckung heben will: SessionNets Tabelle „Mitgliedschaft beendet" führt neben „Ende" vermutlich auch einen Beginn (`adapter_session`), und der `__chist=1`-Link der Personenseite ist die Historien-Detailansicht; beides nicht verdrahtet.

## 11. Deadman-Switches (healthchecks, self-hosted)

Pro Kommune ein Check (`HC_PING_<SLUG_UPPER>` am `-incremental`-Job), Schedule `0 8-18 * * *`, Grace 6 h, kein `/fail`-Ping. Fehlt die Env-Var, wird der Ping **still übersprungen** → keine Fehlalarme für unüberwachte Kommunen.

healthchecks läuft **self-hosted** (`https://healthchecks.example.org`), es gibt also kein Check-Limit. Gebraucht wird je eingetragenem Portal ein Scraper-Check, dazu die Pipeline-Checks.

Nachlegen eines weiteren Checks: in der healthchecks-Instanz einen Check mit Zeitplan `0 8-18 * * *`, Zeitzone Europe/Berlin und Grace 6 h anlegen.
Ping-URL anschließend als `HC_PING_<SLUG_UPPER>` an den `-incremental`-Job hängen (`gcloud run jobs update ratsmonitor-incremental --update-env-vars HC_PING_<SLUG>=<url>`).

**Cron-Übersicht (alle Europe/Berlin):**

| Job | Schedule | Deadman | Grace |
|---|---|---|---|
| `ratsmonitor-incremental` (Vorlagen + Protokolle), Scheduler `-hourly-a` und `-hourly-c` mit `--gruppe` (b und d sind leer, `setup_gcp.sh`) | `0 8-18 * * *` | je eingetragenem Portal ein Kommunen-Check (27) (`Fulltext-Index` und `Summaries` pingt der Nachlauf-Job) | 6 h |
| `ratsmonitor-ocr` | `30 8-18 * * *` | `ratsmonitor – OCR` | 6 h |
| `ratsmonitor-sitzungen` (Sitzungskalender + Tagesordnungen) | `15 7,12,17 * * *` | `ratsmonitor – Sitzungskalender` | 6 h |
| `ratsmonitor-beratungen` (Beratungsfolge offener Vorlagen nachlesen) | `30 1 * * *` | `Beratungsfolge nachlesen` | 48 h |
| `ratsmonitor-fulltext-rebuild` | `0 3 * * *` | `Fulltext-Rebuild` | 6 h |
| `ratsmonitor-personen` | `0 5 * * 1` | `Personen` | 12 h |

Die Startzeiten sind bewusst versetzt: der Kalender-Job liegt auf `:15`, der Scraper auf `:00`, OCR auf `:30`; so treffen sich die drei nie auf derselben Minute an denselben Hosts. Die Scraper-Gruppen starten zur selben Minute, teilen sich aber keinen Host (Schnitt nach RIS-Familie, `docs/infra.md`).

## 13. Index-Dateien (Bucket `example-ratsmonitor-data`, public read)

| Datei | Inhalt |
|---|---|
| `explorer.json` | alle Vorlagen (Frontend-Index) |
| `sitzungen.json` | Sitzungen mit ihren Dokumenten (stündlicher Lauf) **und ihrer Tagesordnung** `tops[]`/`tops_stand` (Kalender-Job, 3× täglich) |
| `gremien.json` | Gremien je Slug |
| `personen-index.json` + `personen/<id>.json` + `person_registry.json` | Personenprofile |
| `ocr-docs.json` / `ocr-blank.json` | OCR-Status |
| `summaries.json` | Kurzzusammenfassungen (Anträge, Änderungsanträge, Beschlussvorlagen) |
| `entities-*.json` | Themen-Register (nur für die Kommunen, über die ein NER-Lauf ging) |
| `search-manifest.json` → `fulltext-<hash>.db` | FTS5-Volltext-DB |

Schema-Details in `docs/gcs-layout.md`, Jobs/Scheduler/Kosten in `docs/infra.md`.

## 14. Wo die Einbau-Erfahrung steht

Die Abdeckung je Kommune misst `paritaet.py` (Quellengrenzen in `paritaet.QUELLENGRENZEN`), die Invarianten je Kommune `abdeckung.py` ([abdeckung-pruefen.md](abdeckung-pruefen.md)). Eigenheiten der Portale stehen in [adapter-eigenheiten.md](adapter-eigenheiten.md), Fallen beim Einbau in [kommune-einbauen.md](kommune-einbauen.md).
