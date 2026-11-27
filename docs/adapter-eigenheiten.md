# Adapter: die Warums je RIS-Familie

Welche Kommune auf welchem Adapter liegt, steht in [kommunen.md](kommunen.md) §1; hier steht nur,
warum die Adapter so gebaut sind.

### robots.txt vor jedem Abruf (`robots_txt.py`)

Jeder Adapter holt seine Session aus `scrape_vorlagen.make_session`, und dort prüft `robots_txt.bewachen` vor dem Senden, ob die robots.txt des Hosts den Pfad für unseren User-Agent erlaubt (`RatsMonitorBot/1.0`, per `RATSMONITOR_USER_AGENT` überschreibbar). Ein verbotener Pfad wirft `RobotsVerboten`, bevor der Request rausgeht; Weiterleitungen laufen durch dieselbe Prüfung. Ein Adapter darf deshalb keine eigene `requests.Session` bauen (`test_http_konvention.py` prüft das). Auslegung, Cache und Statustabelle: `docs/kommunen.md` §5.

Weil Adapter Nebenwege (Anlagen, Personen-Details) gern still überspringen, merkt sich `robots_txt` jeden Treffer, und `robots_txt.pruefen(stadt)` wirft nach jeder Kommune, wenn einer dabei war. Aus einem verbotenen Anlagen-Pfad wird so kein stiller Teilbestand.

Die Familien OParl, regisafe und ALLRIS net haben ab Werk keine eingetragene Kommune. Der Code bleibt für Portale derselben Software, deren robots.txt den Abruf erlaubt ([robots-befund.md](robots-befund.md)); die Parser-Tests laufen über `tests/portal_cfgs.py`.

### Gates erkennen, nicht lösen (`gate.py`)

Eine Prüfseite (Proof-of-Work, Browser-Verifizierung, Captcha, WAF) antwortet meist mit Status 200. Ungeprüft läse der Parser sie als leere Liste, und der Lauf sähe gesund aus. Der Response-Hook aus `install_gate_handling` markiert die Session, alarmiert und wirft `GateBlockiert`. Gelöst wird nichts: Ein Portal mit Gate fällt aus und meldet sich.

### Riegel je Host (`portal_block.py`)

Sperrt ein Host uns erkennbar, geht im selben Prozess kein Abruf mehr an ihn hinaus, gleich welcher Adapter, Worker, Retry-Zweig oder welche weitere Kommune auf demselben Host es versucht; auch seine robots.txt wird nicht mehr geholt. Sperre heißt: Gate-Seite (`GateBlockiert` ist eine `PortalGesperrt`, nur Seiten bis 64 KiB), Wicket-Sperrseite, HTTP 429 (wird nicht wiederholt, auch an der robots.txt) oder 401/403 in Folge (3, bevor der Host je geliefert hat, sonst 10; gezählt je Abruf, nicht je Redirect-Hop, nicht auf Dokument- und Bild-URLs). Gemerkt wird der Host, der gesperrt hat: Leitet ein Portal auf einen fremden, gesperrten Host weiter, bleibt das Portal selbst offen, die Kommune wird aber pausiert. Die Jobs werten jede Sperre gleich, auch eine geschluckte hinter einem anderen Fehler (`portal_block.als_sperre`): kein zweiter Pass, kein Retry, Pause über `portal_sperre` (24 h, verdoppelnd). Drei erschöpfte 5xx-Retries in Folge setzen den Host für den Rest der Kommune aus (`HostAusgesetzt`, keine Pause, der Pass gilt als gescheitert); ein einzelnes kaputtes Dokument reicht dafür nicht.

Takt: Ab Werk liegt zwischen zwei Abrufen eines Hosts mindestens `takt.MINDESTABSTAND` = 1 s (Env `RATSMONITOR_MINDESTABSTAND`, 0,5 bis 60 s), über alle Worker eines Prozesses, den robots.txt-Abruf eingeschlossen; ein Crawl-delay erhöht ihn nur. Der Retry wartet mindestens 1 s; 429 und Antworten mit `Retry-After` wiederholt er nie. Parallele Jobs takten nicht gemeinsam. Wie lange ein Stundenlauf unter diesem Takt braucht, ist nicht gemessen; wer viele Kommunen einträgt, prüft das gegen `LAUF_RESERVE_SEC` und das Budget je Kommune.

### OParl statt HTML, wo es geht

Ein OParl-Endpunkt liefert Protokolle nativ typisiert und ist stabiler als jedes HTML-Scraping. `adapter_oparl` ist cfg-getrieben und kennt zwei Dialekte (cc-eGov, RIM). Kontaktdaten kommen bei RIM nativ aus dem OParl-Personenobjekt (`email`/`phone`); Fotos und Parteien stehen bei cc-eGov nur auf einer Kiosk-Seite (`kiosk: True` in der cfg). `scrape_vorlagen.py` liefert nur noch die geteilte Session- und Sanitize-Infrastruktur.

### ALLRIS-Titel kommen IMMER aus `vo020_r`, nie aus der Tagesordnung (Fix 2026-08-06)

`adapter_allris.list_vorlagen` liest lazy nur die `to010_r`-Zeile — und die trägt eben *nicht* zuverlässig den Betreff: bei nichtöffentlichen TOPs maskiert ALLRIS den Text zu „(nichtöffentlich)", sonst steht dort oft nur das Dokumentlabel („Vorlage der Verwaltung", „Geänderte Vorlage der Verwaltung"). Der echte Betreff steht erst auf dem Detail (`#vobetreff`), kommt aus `fetch()` zurück und muss in `html_vorlagen_incremental` mit-gemerged werden — genau das fehlte, weshalb 55 von 232 lkos-Vorlagen mit Platzhalter-Titeln in Explorer und Volltextsuche standen (Bestand per Einmal-Lauf über die Sidecars geheilt). Wer dort ein Feld ergänzt: der Merge ist die einzige Stelle, an der Listing- und Detail-Wahrheit zusammenkommen.
Zusätzlich verlinkt ALLRIS Datumsangaben *innerhalb* des Betreffs auf den Sitzungskalender; ohne `_fix_inline_links` reißt `get_text` daraus „(Stand: 30.11.2025 )". Tests: `test_incremental_allris_betreff.py`, `test_adapter_allris.py`.

### Session: ein `__chist=1`-Link beendet keine Mitgliedschaft mehr (seit 2026-09-17)

`adapter_session._beendet` erkannte eine beendete Mitgliedschaft an zwei Markern: der
eigenen Ende-Spalte (`mgedat`) und dem Link auf die Historien-Detailseite (`__chist=1`).
Der zweite ist seit der niedersächsischen Kommunalwahl vom 13.09.2026 **falsch**. Er
erscheint, sobald eine Zeile IRGENDEIN Enddatum trägt, auch ein künftiges, und die
Portale tragen seither bei AMTIERENDEN Mandatsträgern das Periodenende 31.10.2026 ein.
Der Marker sagt also „diese Zeile hat ein Enddatum", nicht „sie ist beendet".

Die Wirkungskette macht daraus stillen Datenverlust: beendet ohne lesbares Datum →
der Aufrufer setzt `bis = Laufdatum` (`scrape_stammdaten`) → `s3gremien.build_for_slug`
filtert über `bis IS NULL`. Im Index vom 2026-09-17 standen deshalb vier Bersenbrücker
Ausschüsse mit **null Mitgliedern und `aufgeloest: true`**, der Samtgemeinderat mit 2
statt 38. Ein amtierender Ausschuss, als aufgelöst ausgewiesen.

Am Fix-Tag hingen alle Zeilen, die nur am `__chist`-Marker erkannt wurden, in Bersenbrück,
der ersten Kommune, die die neue Wahlperiode eingepflegt hatte; kein Portal schrieb das
Periodenende sichtbar in die Ende-Spalte. Deshalb genügte der Parser-Fix: die Ende-Spalte
bleibt als Beleg, der Link fliegt raus.

**Die Grenze davon ist ein Portal, das das Periodenende sichtbar liefert** (etwa ein
OParl-Portal mit `endDate` auf dem Periodenende). Es schreibt ein korrektes, aber KÜNFTIGES
`bis` in die Datenbank, und `bis IS NULL` als Definition von „laufend" würfe die Person damit
trotzdem aus dem Amtsstand. Der Leerlauf-Wächter sähe dann einen Großteil der Kommune
verschwinden und hielte den GANZEN Wochenlauf an: kein GCS-Write für irgendeine Kommune, kein
Deadman-Ping.

Deshalb ist „laufend" jetzt EINMAL definiert, in `store.laufend_am` /
`store.sql_laufend` (`bis IS NULL ODER bis > Stichtag`), gelesen von
`s3gremien.build_for_slug`, `mitgliedschafts_historie.lauf_snapshot` und dem
Leerlauf-Wächter. Ein angekündigtes Ende ist kein eingetretenes.

Regressionsschutz: `tests/fixtures/session_kp0040_bersenbrueck_wahlperiode.html` (echte
Seite vom 2026-09-17, 39 Zeilen, 18 davon nur mit `__chist`), Test in
`test_adapter_session_gremien.py`.

### Samtgemeinde-Split

`kommune` (aus dem Dienststellen-Freitext, `doktypen.kommune_from_dienststelle`) trennt z.B. Stadt Bersenbrück vs. Samtgemeinde im Explorer-Filter.

### Der Ergebnis-Dialekt der beiden OParl-Dialekte

Beide schreiben das Beratungsergebnis an den Tagesordnungspunkt (`agendaItem.result`), aber in
verschiedenen Sprachen:

- **cc-eGov** schreibt wörtlich die RIS-Werte: „ungeändert beschlossen", „geändert
  beschlossen", „abgelehnt", „vertagt", „zur Kenntnis genommen". Alle stehen in
  `beschluss_prompt.LABEL_ZU_ERGEBNIS` und speisen damit direkt die Status-Pille.
- **RIM** schreibt den Abstimmungssatz mit Doppelpunkt, hinter dem im RIS der
  Beschlusstext folgt, etwa „einstimmig gefasst:" oder „nicht gefasst:", auch mit
  Stimmenzahlen im Satz.

`adapter_oparl._ergebnis_label` normalisiert nur Whitespace und streift den Doppelpunkt — sonst
wird **nichts** übersetzt. Die RIM-Formen bleiben roh: sie erscheinen in der Beratungsfolge, wo
sie nützlich sind, ergeben aber keine Status-Pille. Eine geratene Zuordnung wäre eine falsche
Tatsachenbehauptung über einen Ratsbeschluss, und die RIM-Formen nennen zusätzlich die
Mehrheit, die die Stufe `beratungsfolge` per Invariante nie behauptet.

**cc-eGov nennt die consultation oft nur an einem Teil der TOPs**, auch an nachbereiteten
Sitzungen. Das Ergebnis eines TOPs ohne Referenz kommt deshalb zusätzlich über den TOP-Namen
(`beratungstermine.ergebnisse_aus_meetings`, Schlüssel Vorlage + Gremium + Tag), dieselbe Brücke
wie beim Termin. Ohne diesen Weg stünde eine Vorlage mit zweimal „Entscheidung" da, obwohl das
RIS „vertagt" und „ungeändert beschlossen" zeigt.

### Session: das Ergebnis steht an der nachbereiteten Tagesordnung (seit 2026-09-23)

Die Beratungsfolge der Vorlage (`vo0053`) kennt kein Ergebnis. SessionNet schreibt es NACH der
Sitzung in die Tagesordnung `si0057`, unter den TOP-Titel und in dieselbe Zelle
(`p.smc_field_smcdv0_box2_beschluss`, teils gefolgt von `…_abstimmung`). Der Selektor ist Template,
kein Kommunen-Dialekt; `adapter_session._ergebnis_am_top` löst den Kasten aus der Zelle, damit er
nicht im Betreff landet.

Der Wortlaut ist **Freitext der Kommune**: Bad Essen schreibt die kanonischen
Werte („ungeändert beschlossen"), Melle „einstimmig empfohlen", „mit Änderung mehrheitlich
beschlossen", „verschoben", Bramsche „mehrheitlich angenommen", „zur Kenntnis". Er bleibt roh,
Status-Pille nur, was in `LABEL_ZU_ERGEBNIS` steht, derselbe Grund wie bei RIM.

Nachgelesen wird nachts in `beratungstermine.run`: nur vergangene Sitzungen, zu denen eine
erfasste Vorlage eine Station desselben Gremiums am selben Tag OHNE Ergebnis hat
(`kandidaten_sitzungen`), verknüpft allein über die Vorlagen-Kennung am TOP (`__kvonr`). Fenster
`BERATUNG_SESSION_RUECKBLICK_TAGE` (120), ein Request je Kandidatin. Eine Sitzung ohne
eingetragenes Ergebnis bleibt Kandidatin, bis sie aus dem Fenster fällt.

Dieselbe Verzögerung wie beim Termin gilt auch hier: bei cc-eGov entsteht `result` erst mit der
**Nachbereitung** einer Sitzung, nicht am Sitzungstag.

### ALLRIS net: Spalten über den Tabellenkopf, nie über die Position (seit 2026-09-23)

Die Vorlagenliste `vo040` hat je Portal vier bis sieben Spalten (Körperschaft, Vertretung, Fachbereich, Co-Bearbeiter, Freigabedatum, Art in wechselnder Zusammensetzung). Über die Position gelesen stünde bei manchen Portalen die Dienststelle als Vorlagenart im Index. Fehlt eine Spalte, bleibt das Feld leer und `fetch` holt es aus `vo020`. Die Körperschaft der Liste ist stärker als das Gremium der Beratungsfolge; Registry-Felder `kommune_namen` (Suffix-Liste) und `kommune_default` (Rückfall statt `stadt`, für die Verwaltungsgemeinschaften).

### Sperrseite und Takt je Portal (seit 2026-09-25)

Ein Portal kann nach vielen Abrufen mit HTTP 200 und einer Sperrseite antworten, in ALLRIS net mit der Wicket-Fehlerseite „Zu viele Zugriffe aus Ihrem Netzwerk, Zugriff temporär gesperrt" (`message_text`). Ohne Prüfung läse der Adapter sie als „0 Treffer" bzw. „keine Dokumente", und der Personenlauf schriebe die Kommune mit 0 Gremien und „0 Fehler". `portal_block` erkennt die Sperrseite am Abruf jeder Session (alle Adapter, `docs/alarme.md`) und wirft `PortalGesperrt`; in ALLRIS net delegiert `_pruefe_sperre` an `portal_block.befund_text` und prüft in `_seite`, im Gerüst UND in der AJAX-Antwort von `_uebersicht`. Die Schleifen je Sitzung und `fetch` reichen die Ausnahme durch, statt die Sitzung als Einzelfehler zu überspringen (die Sperre kommt mitten im Lauf). Dazu `min_abstand` in der Registry: der kleinste Abstand zwischen zwei Abrufen DIESES Portals, über alle Worker (`_takt`/`_get`, alle Abrufe des Adapters laufen darüber). Die Frist des Zeitbudgets wird vor dem Takt geprüft.

### TLS: Zwischenstellen, die ein Portal nicht mitschickt (seit 2026-09-25)

Manches Portal liefert nur das Blatt-Zertifikat (openssl: „unable to verify the first certificate"). Browser und curl holen die Zwischenstelle per AIA nach, Python/certifi nicht. `scrape_vorlagen.make_session` setzt deshalb `verify` auf certifi plus die Zwischenstellen aus `zwischenzertifikate.py` (je Prozess per `mkstemp`, nie eine vorgefundene Datei); die Prüfung bleibt an. Eine neue Zwischenstelle: Rezept im Modul-Docstring.

### ALLRIS net: eine Umleitung ist ein Fehler, keine leere Liste (seit 2026-09-23)

Ein Portal kann `vo040` abschalten; der Aufruf leitet dann auf `si010` um, und ohne Prüfung lieferte der Pass still null Vorlagen. `_uebersicht` wirft deshalb, sobald die Zielseite eine andere Maske ist (`;jsessionid=` bleibt erlaubt). Solche Portale liefern ihre Vorlagen über `vorlagen_ueber: "tagesordnung"`.

### ALLRIS classic: zwei Layouts derselben Software

ALLRIS classic gibt es in zwei Layouts. Das eine veröffentlicht seine Masken mit `_r`-Suffix (lkos: `vo020_r`, `to010_r`, `si018_r`), das ältere ohne; welche Variante ein Portal anbietet, steht in den Links seiner eigenen Navigation. Der Adapter ruft genau die Masken ab, die das Portal öffentlich verlinkt: gebaut über `maske(cfg, name)` mit der Registry-Fahne `maske_suffix`, gematcht über `(?:_r)?`, dieselbe Lösung wie beim `.php`-Build von SessionNet. Eine Maske, die ein Portal nicht anbietet, beantwortet es mit „Zugriff verweigert" bei HTTP 200; deshalb gilt dieser Text in `_get` ausdrücklich als Fehler, sonst sähe eine falsch konfigurierte Maske aus wie eine Kommune ohne Sitzungen. Hat ein Portal keine `si018`-Übersicht, kommen die Sitzungen aus seinem ICS-Export (`sitzungen_quelle: ics`); Termine ohne Tagesordnungslink fallen heraus, weil sie keine Gremiensitzungen sind (Fraktionen) oder noch keine Tagesordnung haben.
