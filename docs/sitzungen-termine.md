# Sitzungen: Termin, Uhrzeit, Ort, Gremiumsname

Welche Portale ab Werk eingetragen sind, steht in [kommunen.md](kommunen.md) §1; Befunde zu OParl, regisafe und ALLRIS net gelten für die jeweilige RIS-Familie. Den Überblick über die Wege zum Termin je Familie gibt [kommunen.md](kommunen.md) §1.9.

### Der Sitzungstermin der Beratungsfolge kommt aus drei verschiedenen Richtungen

Die Beratungsfolge nützt einer Redakteurin erst mit dem Termin („steht am 27.08. im Ausschuss für Stadtentwicklung"). Das Frontend rendert ihn (`VorlageCard.tsx`), die Daten fehlen aber je Familie aus anderen Gründen.
(1) **ALLRIS classic rendert jede Station als ZWEI `<tr>`**: Gremium plus Beratungsabsicht in der einen, „Sitzung des …" plus Termin und Ergebnis in der nächsten.
Als zwei Einträge gelesen stünde die lkos-Beratungsfolge doppelt im Explorer, mit Genitiv-Namen („Kreisausschusses") und einem Datum ohne Gremium daneben.
Verschmolzen wird wie im ALLRIS-net-Fallback `scrape_vorlagen.parse_beratungsfolge`; dabei wandert die Absicht nach `status` und das Ergebnis nach `beschluss`, damit beide Felder kommunenübergreifend dasselbe bedeuten.
(2) **OParl nennt den Termin nie am Beratungsschritt.**
RIM hängt eine `meeting`-URL an die consultation, direkter Treffer. cc-eGov nennt WEDER Termin NOCH Sitzung; die Verbindung steht nur umgekehrt als `agendaItem.consultation` in der Tagesordnung, und die erscheint erst **nach** der Sitzung. `adapter_oparl.termin_map` baut aus den Roh-Meetings EINE Karte für beide Wege, ohne Zusatz-Request (`agendaItem` ist im Meeting-JSON eingebettet); die Join-Schlüssel `_consultation`/`_meeting` liegen im Sidecar und werden von `s3index._beratungen_for_index` aus dem Index gehalten, denn `explorer.json` geht komplett an jeden Client.
(3) **Ein fehlender cc-eGov-Termin ist meist die noch nicht freigegebene Tagesordnung.**
Genau deshalb läuft die Auflösung NACHTS (`build_fulltext_db._termine_nachtragen` → `beratungstermine.run`) und nicht nur beim Erfassen: was das RIS erst in drei Wochen zeigt, steht am Morgen danach im Explorer.
Für **künftige** Termine, die dieser Weg bei cc-eGov strukturell nie sieht, gibt es den zweiten, quellenunabhängigen Weg über die aufgelösten TOPs aus `sitzungen.json` (`termine_aus_tagesordnung`); der joint über den Gremiumsnamen und hält sich bei Mehrfach-Lesung im selben Gremium bewusst heraus.
Zwei Regeln, die man dem Code sonst nicht ansieht: **ein gefüllter Termin wird NIE überschrieben** (der Adapter hat ihn direkt aus der Quelle, jede Karte ist nur abgeleitet; Ausnahme: die URL-Karte unten), und **eine leere Beratungsfolge ersetzt nie eine gefüllte** (`beratungstermine.uebernehmen`); ein Lese-Fehler an der Quelle sähe sonst aus wie „diese Vorlage hat keine Beratungsfolge", und ein einziger kaputter Lauf leerte den Bestand.
Weil der Index-Merge additiv ist, muss der Nachtlauf `explorer.json` GEZIELT patchen (`s3index.patch_beratungen`); ein nur im Sidecar ergänzter Termin erreicht den Explorer nie von selbst. Den Bestand heilt `repair_beratungsfolge.py`.
Tests: `test_beratungstermine.py`, `test_s3index_beratungen.py`, `test_adapter_allris.py`, `test_adapter_oparl*.py`.

### Der vierte Weg zum Termin: der TOP-Name, und die Grenze dahinter

Bei cc-eGov erscheint die consultation-Referenz am TOP erst mit der **Nachbereitung** einer Sitzung, oft Monate später. Ausgerechnet die frischen Beratungen, die journalistisch interessanten, blieben so ohne Termin, und der Kalender-Weg über `sitzungen.json` hilft nicht: der Job schaut nie zurück.
Der TOP-Name IST bei cc-eGov wörtlich der Betreff der Vorlage (`top_verknuepfung`, Regel 3), und die Roh-Meetings liegen im selben Abruf, aus dem `termin_map` gebaut wird.
`beratungstermine.termine_aus_meetings` baut daraus dieselbe `(vorlage_id, gremium_key)`-Karte wie `termine_aus_tagesordnung` und erbt deren Regeln (bei Mehrdeutigkeit kein Treffer, zwei Termine im selben Gremium = raus). Drei Dinge, die man dem Code sonst nicht ansieht: (1) **das Gremium kommt aus der orgmap, nicht aus dem Sitzungsnamen**: der trägt Genitiv und Sitzungszähler („Sitzung des Rates der Stadt X (41)"), die Beratungsfolge nennt „Rat der Stadt X", und nur der Organisationsname passt auf beide Seiten (bei einer gemeinsamen Sitzung zweier Gremien zählen beide); (2) **der Betreff-Rückfall bleibt auf `top_verknuepfung.BETREFF_SLUGS` beschränkt**, die Liste steht dort und nicht im Kalender-Job, damit die beiden Speisewege nicht auseinanderlaufen; (3) **ein Abruf, zwei Karten** (`adapter_oparl.rohe_meetings_since`).
**Die Grenze:** ein nichtöffentliches Gremium, zu dem die Quelle weder Sitzung noch Termin veröffentlicht (typisch der Verwaltungsausschuss), bleibt ohne Termin; auch die RIS-Oberfläche selbst zeigt die Zeile dann datumslos. Das ist die Wahrheit der Quelle, kein Erfassungsfehler.
Tests: `test_beratungstermine.py`.

### Der fünfte Weg: die vertagte Station bekommt ihr Datum aus dem BELEG

Typischer Fall: ein Ausschuss behandelt eine Vorlage **zweimal**, beim ersten Mal wird sie zurückgestellt, beim zweiten entschieden. Nur die zweite Zeile trägt ein Datum.

**Warum keiner der vier Wege greift:** Weg 1 (URL-Karte) braucht eine consultation-Referenz am TOP, die es für ältere Sitzungen oft nicht gibt. Die Wege 2 und 3 steigen bei MEHREREN Stationen desselben Gremiums grundsätzlich aus (`mehrfach` in `fuelle_termine`), sie könnten den Termin an die falsche Lesung hängen. Und der Kalender kennt eine alte Sitzung gar nicht: sie liegt weit vor `HORIZONT_TAGE`.

**Der fünfte Weg ist kein Plan, sondern ein Nachweis.** `data/protokoll-index.json` hält je Vorlage die Protokollabschnitte samt Gremium und Sitzungsdatum; steht die Vorlage dort, hat das Gremium sie an dem Tag nachweislich behandelt. `beratungstermine.termine_aus_fundstellen` baut daraus `(vorlage_id, gremium_key) -> {Termine}` und wirft Mehrdeutigkeit **absichtlich nicht weg** (anders als die Planungs-Karten), weil erst am einzelnen Record entschieden werden kann, welcher Termin noch frei ist.

Zugeordnet wird nur, wenn die Rechnung **aufgeht**: in einem Gremium genau eine Station ohne Datum und genau ein belegter Termin, den keine andere Station dieses Gremiums schon trägt. Zwei offene Stationen und zwei freie Termine bleiben leer: welcher Termin zu welcher Lesung gehört, sagt der Beleg nicht, und ein falsches Datum ist schlimmer als keines. Der Weg läuft **nach** den anderen, damit deren Treffer schon als belegt zählen und die Rechnung öfter aufgeht. Der Ertrag ist klein, aber es ist genau die Klasse (Mehrfach-Gremium), für die es sonst gar keinen Weg gibt.

Tests: `test_beratungstermine.py`.

### Die URL-Karte korrigiert ein abgeleitetes Datum auch nachträglich

Hergang eines typischen Fehlers: der TOP einer Sitzung, in der eine Vorlage vertagt wurde, nennt keine consultation. Weg 3 (TOP-Name) gibt der Station deshalb diesen Tag, solange es nur diese Sitzung gibt. Ist die Folgesitzung nachbereitet, nennt ihr TOP die consultation samt Ergebnis, aber Weg 1 liefe ins Leere: `fuelle_termine` fasst ein gefülltes Datum nie an. Das amtliche Ergebnis hinge damit am Vertagungstag.

**Die Regel (`beratungstermine.korrigiere_termine`, läuft im Nachtlauf vor `fuelle_termine`):** An einer OParl-Station (Join-Schlüssel `_consultation`/`_meeting`) kann ein Datum nur aus der URL-Karte stammen (der Adapter liest beim Erfassen dieselbe Karte) oder aus einem abgeleiteten Weg. Widerspricht die URL-Karte, war es abgeleitet, und die Quelle gewinnt. Die Herkunft steht also schon in den Daten, ein eigenes Herkunftsfeld braucht es nicht.

- Das korrigierte Datum nimmt sein Ergebnis nicht mit: gesetzt wird das amtliche (`ergebnis_map`), sonst fällt es (es stammte vom TOP-Namen-Weg des alten Tages) und `fuelle_ergebnisse` trägt das des richtigen Tages nach.
- Trägt eine Station desselben Gremiums ohne amtliches Datum genau den Tag, den die Karte einer anderen zuweist, **und** behandelte die Sitzung die Vorlage in genau einem Tagesordnungspunkt (`top_anzahl`, über den TOP-Namen gezählt), war er geraten: Datum und nicht-amtliches Ergebnis fallen. Die Beleg-Karte verteilt danach, was wirklich frei ist. Bei zwei Punkten (Vorberatung und Entscheidung am selben Tag, nur einer mit consultation) oder ohne Zählung bleibt die Station stehen.
- Ohne Eintrag in der URL-Karte bleibt alles, wie es ist (leer ersetzt nie gefüllt). HTML-Quellen tragen keinen Join-Schlüssel und bleiben unberührt.
- **Dazu gehört:** nennen zwei Sitzungen dieselbe consultation, gilt in `termin_map` und `ergebnis_map` die **spätere**, unabhängig von der Reihenfolge der API-Antwort. Sonst schöbe die Korrektur die Station jede Nacht hin und her.

### Der sechste Weg: die Quelle selbst nachlesen

Die Beratungsfolge einer Vorlage liest der Stundenlauf genau einmal (Dedup über das Vorlagen-PDF). Die fünf Wege oben füllen nur Lücken aus abgeleiteten Karten. Was das RIS danach an der Vorlage selbst ändert, käme nie an: eine neu angesetzte Station, ein verschobener Termin, das Ergebnis des Ausschusses.

`beratung_nachlesen.py` (Job `ratsmonitor-beratungen`, 01:30) liest offene Vorlagen an der Quelle neu und schreibt Sidecar (CAS) und Index (`patch_beratungen`); um 03:00 legt `beratungstermine` die abgeleiteten Termine und Ergebnisse auf die frischen Stationen. Regeln, die man dem Code nicht ansieht:

- **Offen** ist eine Folge mit Station ohne Termin, mit künftigem Termin oder ohne Ergebnis, eine leere Folge und eine, deren letzte Station vertagt oder verwiesen ist. Reihum über `data/beratung-nachlesen.json`: nie geprüft und Sitzung in den nächsten sieben Tagen zuerst, dann die am längsten nicht geprüfte, bei Gleichstand die jüngere Freigabe. Auch ein gescheiterter Abruf rückt nach hinten, sonst stünde eine kaputte Vorlage jede Nacht vorn.
- **Verschmelzen (`verschmelze`):** die Quelle bestimmt Stationen und Reihenfolge und gewinnt bei jedem gefüllten Wert, auch beim Termin (Verschiebung). Ein leerer Wert der Quelle ersetzt nie einen gefüllten, deshalb bleibt ein nachts abgeleiteter Termin stehen, solange die Quelle keinen nennt. Zugeordnet wird in drei Stufen: dieselbe OParl-consultation, dasselbe Gremium am selben Tag, dasselbe Gremium, wenn eine Seite noch kein Datum trägt. Zwei verschiedene Termine desselben Gremiums sind zwei Sitzungen. Eine alte Station ohne Gegenstück bleibt, wenn sie ein **Beleg** ist (vergangen oder mit Ergebnis); eine künftige oder undatierte, die die Quelle gestrichen hat, fällt, sonst kündigte die Karte eine Sitzung an, die nicht mehr geplant ist.
- **OParl liefert nur die Struktur.** Der Leser übergibt keine Termin- und Ergebnis-Karten; Termin und Ergebnis gehören dort `beratungstermine` (sonst schöbe `korrigiere_termine` jede Nacht zurück). Gelesen wird die Paper-Liste über das Fenster, einmal je Kommune, deshalb ohne Deckel.
- **Eine zurückgezogene Vorlage ist keine leere Folge.** SessionNet antwortet mit 200 und „Zum Öffnen des Vorgangs fehlt die Berechtigung (1104)", ALLRIS net mit der Suchmaske. Beides liest der Leser als „Quelle führt die Vorlage nicht mehr" (`None`): kein Fehler, keine leere Folge, nichts geschrieben.
- **SessionNet zeigt eine noch nicht terminierte Station ohne Datum** (`smc-card-empty`, „Rat der Stadt Melle öffentlich - Entscheidung"). `adapter_session.parse_beratungen_html` erfasst sie; verlangte die Zeile ein Datum, fehlte jede Station ohne Termin, meist der nichtöffentliche Verwaltungsausschuss, und das Nachlesen hielte die Station für gestrichen.
- regisafe fehlt: die Folge steht dort, wenn überhaupt, nur im unveränderlichen Vorlagen-PDF.
- Ein künftiges Datum steht manchmal nur im Kopf des Vorlagen-PDFs (der Plan der Verwaltung beim Schreiben der Vorlage), nicht im RIS; ob dieser Plan-Termin angezeigt wird, ist eine offene Entscheidung.

Leer-Signal und Deadman: `docs/alarme.md`. Tests: `test_beratung_nachlesen.py`, `test_adapter_session_beratungen.py`.

### Uhrzeit und Ort stehen im KALENDER-Listing, nicht auf der Sitzungsseite
Die Sitzungsseite nannte nur den Tag; wer hingehen will, braucht Anfangszeit und Adresse.
Beides liefern alle RIS-Familien, aber ausnahmslos im **Listing**, nicht auf der Detailseite, und daraus folgt alles Weitere.
Sechs Dinge, die man dem Code nicht ansieht:
1. **Die naheliegende Quelle trägt nichts.**
   SessionNets `si0057` hat eigene Zellen `yytime`/`siort` und leitet für eine Sitzung ohne freigegebene Tagesordnung auf `error.asp` um, also gerade bei den künftigen Terminen, um die es geht.
   Gelesen wird deshalb die Kalenderzeile `si0040` (`ul.smc-detail-list`), wo beides ohnehin steht: **kein einziger Zusatz-Request**.
   Dasselbe Bild überall sonst: regisafe `start`/`location` im loadSessions-JSON, ALLRIS `DTSTART`/`LOCATION` im ICS, OParl `start`/`location` am Meeting.
2. **SessionNet dreht die Linkart um, sobald der Termin vorbei ist.**
   Eine künftige Zeile trägt NUR den `yvcs`-Exportlink (daher die alte Regel, s. `parse_kalender_session`), eine vergangene NUR den `si0057`-Detail-Link.
   Der Kalender-Job merkt davon nichts (er filtert auf künftige Termine); für den Rückblick der Einmal-Reparatur ist es der Unterschied zwischen einem Bruchteil und allen Sitzungen.
   Das Datum kommt beim zweiten Weg aus dem `title` des Links, nicht aus der Tageszelle: die nennt nur die Ziffer und trüge am Monatsrand den falschen Monat.
3. **`00:00` ist keine Uhrzeit, sondern der Platzhalter.**
   Manche OParl-Portale setzen ihn für den gesamten Altbestand (`2005-01-06T00:00:00`), neuere Sitzungen tragen die echte Zeit.
   `s3sitzungen.norm_uhrzeit` verwirft ihn; „Sitzung um 00:00 Uhr" wäre eine falsche Tatsachenbehauptung.
   Gehärtet wird an genau EINER Stelle (`to_index_record`, Muster `_top_for_index`), die Adapter reichen roh durch; sonst schriebe die Einmal-Reparatur andere Werte als der Kalender-Lauf.
4. **Beide Felder gehören in `_NUR_KALENDER`.** Der stündliche Dokumenten-Lauf schreibt dieselben Sitzungen und sieht das Listing nie; ohne den feld-erhaltenden Merge wäre die Angabe eine Stunde später wieder weg.
5. **Der Bestand kommt nie wieder an einem Listing vorbei**, der Kalender-Job schaut per Design nicht zurück.
   Deshalb `repair_sitzungstermine.py` + der gezielte Gegenpfad `s3sitzungen.patch_termin` (Muster `s3index.patch_beratungen`: nur die zwei Felder, kein Voll-Rebuild, ohne Treffer kein Write).
   Eine Reparatur LÖSCHT nie: fehlt der Wert an der Quelle, bleibt der Bestandswert stehen.
6. **OParl cc-eGov bekommt nur die Uhrzeit.**
   Die cc-eGov-Meeting-LISTE trägt `location` gar nicht (nur die Detailseite tut es, ein Request je Sitzung). Bei RIM steht in `location.description` bereits die fertige Adresse samt Raum; dort noch `room`/`streetAddress` anzuhängen doppelte den Text; bei cc-eGov nennt `description` nur das Gebäude, und die Adresse wird ergänzt.
   Unterschieden wird am Komma (`_ort_aus_location`). Ein mehrzeiliger Block, in dem ohne gepflegten Raum nur das blanke Feldlabel „Raum" steht, wird von `norm_ort` gefaltet, das Label fällt weg.
Angezeigt wird beides in der Kopfzeile der Sitzungsseite (`terminSatz` + Ort-Segment) und die Uhrzeit zusätzlich in „Anstehende Sitzungen" auf der Startseite; dort ist sie die Angabe, nach der jemand seinen Tag plant.
Fehlt sie, bleibt es beim reinen Datum; geraten wird nie.
Tests: `test_sitzungstermin.py`, `test_repair_sitzungstermine.py`, Ergänzungen in `test_adapter_*_tops.py`, `frontend/lib/sitzung-detail.test.ts`, `frontend/lib/heute.test.ts`.

### Nach der Sitzung nennt die Quelle die IST-Zeit, den Plan kennt nur die Einladung
**Alle RIS-Familien** ersetzen nach der Sitzung den geplanten Beginn durch den tatsächlichen aus dem Protokoll (Einladung „17:00 Uhr", danach im RIS „17:08"; OParl `start`/`end`, SessionNet „19:00-21:37"). Ohne Gegenregel trügen drei Wege das in den Index: der stündliche Dokumenten-Lauf, `repair_sitzungstermine.py` und das Onboarding neuer Kommunen.
1. **Eine Quellen-Uhrzeit gilt nur vor der Sitzung** (`s3sitzungen._uhrzeit_aus_quelle`: `sitzungsdatum > heute`, Europe/Berlin). Am Sitzungstag selbst füllt sie nur noch eine Lücke (kurzfristig angesetzte Sitzung), weil die Quelle abends schon die Ist-Zeit tragen kann. Durchgesetzt in `to_index_record`, `_feld_erhaltend` und `patch_termin`, also für alle Adapter und Jobs zugleich; danach fehlt das Feld und der Merge behält den Plan-Wert. Der Ort ist davon nicht betroffen. Einzige Ausnahme: markierte Plan-Zeiten (s. 4.).
2. **Den Plan einer vergangenen Sitzung liefert die Einladung** (`sitzungszeiten.py`): erste `HH:MM Uhr` bis 120 Zeichen HINTER dem Sitzungsdatum im Klartext-Sidecar. Am Datum verankert, weil davor fremde Uhrzeiten stehen können (Rathaus-Öffnungszeiten im Briefkopf). Bei einer Zeitspanne („von 17:00 bis 19:00 Uhr") gilt der Beginn. Widersprechen sich mehrere Einladungen einer Sitzung, gilt keine. Die Einladung füllt Lücken und ersetzt an einer vergangenen Sitzung eine Ist-Zeit (neben der Viertelstunde, s. 3.). Ein Bestand auf der Viertelstunde bleibt: er kam vor der Sitzung aus dem Listing und kennt eine Verlegung, die die Einladung nicht kennt. Läuft nachts aus `build_fulltext_db._planzeiten_nachtragen`, Rückblick 120 Tage (`SITZUNGSZEIT_RUECKBLICK_TAGE`), Schreibweg `s3sitzungen.patch_planzeit`.
3. **Die Viertelstunde ist das Kennzeichen der Ist-Zeit.** Per Einladung bestätigte Plan-Zeiten liegen praktisch immer auf der Viertelstunde, Ist-Zeiten fast nie. Darauf beruht die Einmal-Reparatur (`sitzungszeiten.py --rueckblick 6000 --entfernen-ist-zeiten --backup …`): ohne Einladungs-Zeit verliert eine vergangene Sitzung ihre Uhrzeit, wenn sie neben der Viertelstunde liegt. Das ist die eine bewusste Ausnahme von „ein Lauf löscht nie", weil „17:08 Uhr" eine falsche Behauptung über den Sitzungsbeginn ist; der Nachtlauf entfernt nie. Eine Ist-Zeit auf der Viertelstunde (20:15 statt 20:00) bleibt ohne Einladung unentscheidbar und stehen.
Bekannte Grenze: wurde eine Sitzung nach dem Versand der Einladung verlegt und hatte der Index nie einen Listing-Plan, trägt die Einladung die alte Zeit ein.
4. **Markierte Plan-Zeiten gelten auch nach der Sitzung.** Regel an einer Stelle, `s3sitzungen._uhrzeit_aus_quelle`: trägt der Record `uhrzeit_quelle: "plan_viertel"` (`UHRZEIT_PLAN_VIERTEL`), gilt seine Zeit auch nach der Sitzung, wenn sie auf der Viertelstunde liegt UND der Eintrag noch keine Uhrzeit hat. Eine vorhandene Uhrzeit wird nie überschrieben oder entfernt. Ab Werk setzt sie keine Familie, alle behalten die strenge Regel. Sie landet nicht im Index (`to_index_record` liest sie, schreibt sie nicht).
Tests: `test_sitzungszeiten.py`, `test_sitzungstermin.py`, `test_incremental_neue_kommunen.py`, `test_repair_sitzungstermine.py`.

### Der Sitzungskalender und die Gremien-Stammdaten schreiben denselben Namen anders
Die Mitglieder-Seitenspalte der Sitzungsseite hängt daran, dass `sitzungen.json.gremium` (Freitext aus dem Kalender) einen Eintrag in `gremien.json` trifft.
Ein exakter Vergleich verfehlt ganze Kommunen, ohne dass etwas kaputt aussieht: die Kachel fällt still weg, es gibt keine Fehlermeldung und keinen leeren Zustand.
`gremiumKandidaten` (`frontend/lib/gremien.ts`) probiert deshalb Schreibvarianten der Reihe nach.
Sechs Dinge, die man dem Code nicht ansieht:
1. **Der unveränderte Name ist immer der erste Kandidat.** Jede Regel greift nur als Rückfall; ein Gremium, das die Klammer wirklich führt (`Fachbereich Finanzen (alt)`), darf nicht von seiner eigenen Kurzform verdrängt werden.
2. **Geraten wird gegen den Index, nicht ins Blaue.**
   Jeder Kandidat wird nachgeschlagen; eine danebengreifende Regel findet schlicht nichts.
   Genau deshalb ist die Genitiv-Auflösung **per Wort** und nicht am ersten Wort verankert: bei „Sitzung des Schul- und Sportausschusses" trägt das dritte Wort den Genitiv.
   „Rate" oder „de" stehen nirgends im Index und fallen von selbst durch.
3. **Erfunden wird nichts, nur weggenommen.** Ein an der Quelle FEHLENDES „s" („Aufsichtrates" statt „Aufsichtsrates", lkos) bleibt darum zu Recht ungemappt; sonst müsste die Regel Zeichen hinzufügen und wäre nicht mehr nachprüfbar.
4. **Keine unscharfe Suche und keine Komma-Regel.**
   Beide fänden ein anderes, ECHTES Gremium: „Bauausschuss, Umweltausschuss" (gemeinsame Sitzung zweier Gremien) fiele auf den Bauausschuss allein, und „Gemeinderat" ist bei Neuenkirchen nicht der „Samtgemeinderat".
5. **Das alleinstehende `&` fällt in `normalizeGremiumName` weg, also auf BEIDEN Seiten.**
   Glandorfs Kalender lässt es aus, die Stammdaten führen es. Der Vergleich bleibt symmetrisch, und „… GmbH & Co. KG"-Gremien bleiben trotzdem unterscheidbar. Die Funktion speist auch den Gremien-Filter des Explorers und `countVorlagenPerGremium`.
6. **Der Rest ist strukturell und keine Namensfrage.** Die meisten verbleibenden Sitzungen betreffen die Samtgemeinden (Bersenbrück, Fürstenau, Neuenkirchen): ihr Kalender listet auch die Gremien der **Mitgliedsgemeinden**, `gremien.json` führt nur die Samtgemeinde-Ebene.
   Das heilt nur eine Erweiterung des Index, keine Regel.
   Messen mit `node --experimental-strip-types frontend/scripts/gremien-abdeckung.mjs` (Quote je Kommune plus die ungemappten Namen); **nach jedem Kommunen-Einbau erneut fahren**, eine neue Kommune mit abweichender Namensform ist sonst still blind.
