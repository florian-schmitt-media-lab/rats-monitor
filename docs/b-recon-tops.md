# Tagesordnungen je RIS-Familie (TOP-Schema)

Wie der Kalender-Job (`scrape_sitzungskalender.py`) künftige Sitzungen und ihre gegliederte
Tagesordnung je RIS-Familie findet, und welche Felder ein TOP trägt. Schema je TOP:
`nummer`, `betreff`, `reihenfolge` (Listenposition, 0-basiert), `oeffentlich` (bool oder
`null`), `vorlage_source_id`, `vorlagennummer`, `beschlussart`, `bemerkung`. Fixtures liegen
unter `tests/fixtures/`.

---

## 1. regisafe (`adapter_regisafe.py`)

Ab Werk ohne eingetragene Kommune; die Befunde gelten für die Familie.

### (a) Kalender künftiger Sitzungen

`loadSessions`-JSON, ein Request pro Jahr, kein Login/CSRF:

```
<base>/web/ratsinformation/sitzungen
  ?p_p_id=RisSitzung&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view
  &p_p_cacheability=cacheLevelPage&_RisSitzung_resource=loadSessions
  &_RisSitzung_month=6&_RisSitzung_day=1&_RisSitzung_viewMode=year&_RisSitzung_year=<JAHR>
```

`list_sitzungen` fenstert bis `heute+400` Tage, künftige Termine kommen also herein, kein
eigener Endpunkt nötig. JSON-Zeile: `sitzungId`, `start`/`end` (ISO), `label` (Kurzform
„<Kürzel> <TT.MM.JJJJ>"), `sessionLink` (= Detail-URL `sitzungen?sitzungId=<id>`), `text`
(HTML mit vollem Gremiumnamen), `location`.

### (b) TOP-Quelle

Sitzungsdetail (server-gerendert): `<base>sitzungen?sitzungId=<id>`.

- Je TOP ein `div.top-item`. **Reihenfolge = Dokumentreihenfolge** der `top-item`-Divs
  (0-basiert zählen).
- Nummer + Betreff: erstes `<p>` im `top-item`, darin `span[0]` = Nummer (mit Punkt: „1.",
  Unterpunkte „3.1.", „17.9."), `span[1]` = Betreff (`_top_meta`).
- **TOP ohne Vorlage = `top-item` ohne `button.document-button`** (Eröffnung,
  Protokollgenehmigung, Berichte, Anfragen, Einwohnerfragestunde). `parse_vorlagen`
  überspringt sie per `if not docs: continue`; `list_tops` darf genau das nicht.
- Vorlagen-Kennung: `schriftgutId` des SV-Buttons (Badge „SV") → `vorlage_source_id`;
  Vorlagennummer aus dem Button-Label (`_parse_vorlagennummer`). Bündel-Buttons
  (`topDocument`, `wholeDocument`) weiter ausschließen.
- **öffentlich/nichtöffentlich: die Seite trägt KEINE Markierung** → `oeffentlich: null`.
  Nichtöffentliche TOPs zeigt das Portal offenbar gar nicht erst.
- `beschlussart`/`bemerkung`: nicht vorhanden → `null`.

### (d) Risiken

- Künftige Sitzungen können wochenlang **ohne** Tagesordnung online stehen
  („Tagesordnungspunkte noch nicht vorhanden"): `list_tops` liefert dann eine leere Liste,
  der Kalendereintrag kommt trotzdem in den Index.
- Keine öffentlich/nichtöffentlich-Information → `oeffentlich` bleibt `null`.

---

## 2. ALLRIS classic (Landkreis Osnabrück, `adapter_allris.py`)

### (a) Kalender künftiger Sitzungen

`si018_r.asp` (Übersicht) reicht
nur bis zum **Ende des laufenden Monats** nach vorn (live 2026-08-11
verifiziert: Fenster 2025-08-01 bis 2026-08-31), und die künftigen Zeilen
tragen **keinen `to010_r`-Link** (kein SILFDNR), solange die Tagesordnung
nicht freigegeben ist. GET-Parameter (`__cjahr`/`__cmonat`/`__canz`,
`kaldatvonbis`) ändern die si018-Antwort nicht.

**Funktionierender Kalenderweg (live verifiziert):** der
vCalendar-Export des Kalenders, beliebiges Datumsfenster:

```
https://kis.lkos.de/bi/si010_r.asp?kaldatvonbis=DD.MM.YYYY-DD.MM.YYYY&selfAction=Inhalte%20exportieren
```

→ `Content-Type: application/vCalendar`, je Sitzung ein `VEVENT` mit:

- `UID:ALLRIS-Sitzung-<n>` — **`<n>` ist der SILFDNR** (verifiziert:
  UID 1540 = Kreistag 29.06.2026 = `to010_r.asp?SILFDNR=1540`, das
  Nichtöff.-Fixture).
- `DTSTART`/`DTEND` in **UTC** (`…T140000Z` = 16:00 MESZ), `SUMMARY`
  (Gremium, latin-1-mojibake im Rohtext beachten: „OsnabrĂĽck"),
  `LOCATION` (optional).

Getestet mit Fenster 11.08.–31.12.2026 → 65 Events inkl. Kreistag
28.09./02.11./14.12.2026. Alternative HTML-Wege: `si010_r.asp?MM=<m>&YY=<y>`
(Monatskalender, auch künftige Monate) und die Druckansicht
(`…&selfAction=Druckansicht für diese Seite`) — beide **ohne** SILFDNR-Links,
darum ist der vCalendar-Export der einzige Weg zu künftigen SILFDNRs.

**Aber:** `to010_r.asp?SILFDNR=<künftig>` liefert bis zur TO-Freigabe eine
„Keine Information verfügbar"-Seite (HTTP 200, s. Fixture) — der Kalenderlauf
muss diese Marker-Seite als „noch keine TO" behandeln, nicht als Fehler.
Aufsichtsrats-/Kuratoriums-/GmbH-Gremien bekommen **nie** eine öffentliche TO
(heute schon per to010-Link-Filter in `parse_sitzungen` ausgeschlossen).

### (b) TOP-Quelle: `to010_r.asp?SILFDNR=<n>`

Verifiziert an `allris_to010_kreistag_nichtoeff.html` (Kreistag 29.06.2026,
56 TOP-Zeilen) und `allris_lkos_to010.html`:

- Je TOP eine `<tr>` mit `td.tonr`, `td.tobetreff`, `td.toanlagen`,
  `td.tovonr`. **Reihenfolge = Zeilenreihenfolge** (0-basiert).
- **Nummer:** Text des `<a>` **in** `td.tonr` (z.B. „Ö 3", „Ö 1.1",
  „N 31.2") — Präfix „Ö"/„N" ist Teil der Anzeige.
  NICHT `td.tonr.get_text()` nehmen: die Zelle enthält zusätzlich einen
  Tooltip-Span „ Auswählen" (aria-hidden). Der `<a>`-href trägt außerdem
  `TOLFDNR=<id>` (stabile TOP-Id, falls je gebraucht).
- **öffentlich:** aus dem Nummern-Präfix („Ö" → true, „N" → false);
  Kopf-Fallback `#sistat` („öffentlich" / „öffentlich/nichtöffentlich").
- **Maskierter nichtöffentlicher TOP:** `td.tobetreff` = exakt
  „(nichtöffentlich)", `td.tovonr` leer (`emptyCol`). Kein
  Detail-Nachladen.
- **Vorlagen-Kennung:** `a[href*="vo020_r.asp?VOLFDNR="]` in der Zeile →
  VOLFDNR = `vorlage_source_id`; Link-Text = Vorlagennummer („VO/2026/154").
  Genau das liest `parse_tagesordnung` (Z. 173–185) heute schon — nur
  `td.tonr` und die Zeilenposition wirft es weg.
- `beschlussart`: to010 hat keine eigene Spalte dafür → `null`.
  (Der `#beschluss`-Anker je TOP existiert, Inhalte stehen aber erst nach
  der Sitzung drin.)

### (c) Fixtures

- `tests/fixtures/allris_to010_kreistag_nichtoeff.html`:
  Kreistag 29.06.2026, SILFDNR 1540, Ö-TOPs inkl. Unterpunkten + 5 maskierte
  N-TOPs. Quelle: `https://kis.lkos.de/bi/to010_r.asp?SILFDNR=1540`,
  abgerufen 2026-08-11.
- `tests/fixtures/allris_lkos_to010.html` (Bestand) — Ausschuss BKS
  19.08.2025, rein öffentlich.
- `tests/fixtures/allris_lkos_si018.html` (Bestand) — Übersichts-Fixture
  (Fenster bis Ende Juli 2026, ohne künftige Links).
- `tests/fixtures/allris_si010_export_kuenftig.ics` — **neu**, vCalendar-
  Export 11.08.–31.12.2026, 65 VEVENTs mit `UID:ALLRIS-Sitzung-<SILFDNR>`.
  Quelle: `https://kis.lkos.de/bi/si010_r.asp?kaldatvonbis=11.08.2026-31.12.2026&selfAction=Inhalte%20exportieren`,
  abgerufen 2026-08-11.
- `tests/fixtures/allris_si010_kalender_kuenftig.html` — **neu**, Kalender-
  Druckansicht desselben Fensters (Tageszeilen, ohne SILFDNR; als Beleg).
  Quelle: `…&selfAction=Druckansicht für diese Seite`, abgerufen 2026-08-11.
- `tests/fixtures/allris_to010_kuenftig.html` — **neu**, `to010_r.asp?SILFDNR=1541`
  (Kreisausschuss 24.08.2026, TO noch nicht freigegeben) → die
  „Keine Information verfügbar"-Markerseite. Abgerufen 2026-08-11.

### (d) Risiken

- ISO-8859-1 überall; im rohen `.ics` ist die Encoding-Deklaration
  unzuverlässig (Mojibake) → beim Parsen explizit latin-1 dekodieren
  (`make_session`/requests raten sonst falsch).
- vCalendar-Zeiten in UTC → bei Datumsgrenzen (Sitzung 00:30 MESZ wäre
  Vortag UTC) auf Europe/Berlin umrechnen, sonst kippt `sitzungsdatum`.
- „Keine Information verfügbar" ist eine 200er-Seite — als leere TO erkennen
  (Markertext), nicht als Parse-Fehler werten; sonst wirft der Kalenderlauf
  für jede künftige Sitzung.
- Der Export enthält auch die nie-öffentlichen Gremien (Aufsichtsräte usw.);
  Filter nötig (z.B. erst beim to010-Abruf: Markerseite dauerhaft → nie TO)
  oder per Gremiumsnamen-Heuristik — sonst pollt der Job monatelang tote
  SILFDNRs. Kein harter Blocker, aber Budget.

---

## 3. OParl (`adapter_oparl.py`)

Ab Werk ohne eingetragene Kommune; die Befunde gelten für die beiden Dialekte cc-eGov und RIM.

### (a) Kalender künftiger Sitzungen

Beide Dialekte liefern künftige Meetings **in der normalen Meeting-Liste**. cc-eGov setzt
`meetingState: "terminiert"`, RIM führt `meetingState` nicht.

Künftige Meetings tragen **gar kein `agendaItem`**, bis die Einladung freigegeben ist:
cc-eGov liefert für `meetingState: "terminiert"` einen Stub ohne `agendaItem`, ohne
`organization`, ohne `web`; mit dem Übergang auf `"eingeladen"` wächst er auf das volle
Objekt mit eingebettetem `agendaItem`. Der Einzelabruf `get_meeting` liefert denselben Stub,
Nachladen bringt nichts. `list_tops` verkraftet beides (`meeting.get("agendaItem") or []`).

### (b) TOP-Quelle

**`agendaItem` kommt in BEIDEN Dialekten voll eingebettet**, in der Meeting-Liste wie am
Einzel-Meeting. `get_meeting`-Nachladen ist also **nicht nötig**, schadet aber auch nicht.

**Dialekt cc-eGov**, Felder je `agendaItem`:

- `number`: „1", „4.2", „4.2.1", **ohne** Ö/N-Präfix.
- `name`: Betreff. `public`: bool.
- `order`: 100001, 100002, … (monoton, aber die Listenposition trotzdem als `reihenfolge`
  nehmen).
- **`consultation` fehlt**, auch am Einzel-Endpunkt `/agendaItems/<id>`. Und invers tragen
  die `consultation`-Objekte der Papers `meeting: null, agendaItem: null`. **cc-eGov liefert
  die TOP↔Vorlage-Verknüpfung über OParl schlicht nicht.**
- → Es gibt am TOP weder `vorlage_source_id` noch `vorlagennummer`. Einzig gangbarer
  Verknüpfer: **exakter Betreff-Match** gegen die Vorlagen derselben Kommune
  (`top_verknuepfung`), bei Mehrdeutigkeit `null`. Prozedur-TOPs und Betreffs mit
  angehängtem „; Berichterstatter: …" bleiben ohne Treffer.

**Dialekt RIM**, Felder je `agendaItem`:

- `number`: „I.", „1.", „3.1"; der Sektionskopf „I. Öffentliche Sitzung" ist ein **eigenes
  agendaItem**. Eine nichtöffentliche Sektion kommt nicht vor; `oeffentlich` aus der Sektion
  ableiten (nach „I. Öffentliche Sitzung" = true), das `public`-Feld selbst fehlt (`null`).
- `consultation`: vorhanden als **URL-Referenz**, nur bei TOPs mit Vorlage. Ein GET darauf
  liefert die `paper`-URL → `vorlage_source_id` = `id`-Tail. **Kostet einen Request je
  Vorlagen-TOP.** Alternative ohne Zusatzrequest: invers über die Paper-Seite; RIM-Papers
  tragen `consultation[]` **mit** `meeting`- und `agendaItem`-URLs → Join
  `agendaItem`-URL ↔ `agendaItem.id` des Meetings über die ohnehin gescrapten Papers.
- `vorlagennummer`: nicht am agendaItem; RIM-`paper.reference` prüfen, sonst aus dem
  verknüpften Bestand.

### (d) Risiken

- cc-eGov-Verknüpfung nur über Betreff-Gleichheit: ein Teil bleibt unverlinkt bzw.
  mehrdeutig, keine 100-%-Verlinkung erwarten.
- RIM: ein Request je Vorlagen-TOP für die consultation-Auflösung, falls nicht der inverse
  Paper-Join genutzt wird; im Kalender-Job budgetieren.
- Die RIM-Meeting-Liste ist nicht streng nach Termin sortiert; fürs Kalenderfenster alle
  Seiten ab einem Puffer filtern, nicht auf Sortierung verlassen (`list_meetings_since`).
- Nichtöffentliche TOPs erscheinen in beiden Dialekten offenbar gar nicht, also kein
  Maskierungsfall wie bei ALLRIS.

---

## 4. SOMACOS Session (`adapter_session.py`)

### (a) Kalender künftiger Sitzungen

Monatskalender (nicht `si010` — die Maske heißt hier **`si0040.asp`**):

```
<base>si0040.asp?__cjahr=<JJJJ>&__cmonat=<M>&__canz=1&__cselect=0
```

Live auf Melle verifiziert (2026-08-11): künftige Monate funktionieren
(September, Oktober). Je Termin-Zeile:

- Gremium: `td.silink div` (Text), Uhrzeit + Ort als `li.list-inline-item`.
- **Sitzungen MIT freigegebener TO** haben den `si0057.asp?__ksinr=<n>`-Link
  direkt in der Zelle.
- **Sitzungen OHNE freigegebene TO** (die Regel bei >2–3 Wochen Vorlauf)
  haben **keinen si0057-Link** — aber die ksinr steckt trotzdem im
  „Termin übernehmen"-Export-Link derselben Zeile:
  `yvcs.asp?key=<ksinr>&dstart=…&uid=si<ksinr>&…` (verifiziert:
  key=7154 = Verwaltungsausschuss 01.09.2026; die freigegebenen
  August-Sitzungen 7152/7153 sind Nachbar-IDs). → ksinr aus `yvcs.asp?key=`
  ziehen, damit hat jeder künftige Termin eine stabile `source_id`.
- `si0057.asp?__ksinr=<künftig ohne TO>` → HTTP 200 mit
  **„SessionNet Fehlermeldung … Fehlercode: 1104"** („fehlt die
  Berechtigung") — als „noch keine TO" behandeln, nicht als Fehler.

Vorlauf-Horizont ist kurz: Melle hat am 11.08. Termine für September, aber
Oktober ist komplett leer (0 Termine, keine Fehlerseite) → Kalenderlauf
einfach Monat für Monat bis +3 Monate abfragen, leere Monate sind normal.
`__canz>1` (Mehrmonatsansicht) ließ sich nicht belegen — die Antwort blieb
die Monatsansicht; pro Monat ein Request einplanen.

### (b) TOP-Quelle: `si0057.asp?__ksinr=<n>`

Verifiziert an `session_si0057_tagesordnung.html` (Melle, Ausschuss Planen
und Stadtentwicklung, **künftige** Sitzung 27.08.2026, ksinr 7153):

- Abschnittszeile „Öffentlicher Teil:" (eigene `<tr>` ohne TOP-Zellen).
- Je TOP eine `tr.smc-t-r-l` mit:
  - `td.tofnum span.badge` → Nummer **mit** Präfix: „Ö 6" (N analog).
  - `td.tolink div` → Betreff (mehrzeilig mit `<br/>`, „hier: …"-Zusatz).
  - `td.tovo a[href*="vo0050.asp?__kvonr="]` → `__kvonr` =
    `vorlage_source_id`; **Link-Text = Vorlagennummer** („01/2026/0209").
  - `td.sidocs` → Per-TOP-Dokumente (`getfile.asp?id=…&type=do`).
- Reihenfolge = Zeilenreihenfolge. TOP ohne Vorlage = Zeile ohne
  `vo0050`-Link (`td.tovo` leer).
- **Nichtöffentliche TOPs: auf Melle nicht auffindbar** — 13 vergangene
  Sitzungen Juni 2026 (inkl. Rat, VA-lose Woche) und 4 künftige geprüft,
  0 Treffer „Nichtöffentlich". Das Portal zeigt N-Teile offenbar gar nicht.
  Parser trotzdem generisch auf das Badge-Präfix (Ö/N) und
  Abschnitts-Header bauen, falls andere Portale N-Teile listen.

### (c) Fixtures

- `tests/fixtures/session_si0057_tagesordnung.html`:
  künftige Sitzung Melle 27.08.2026, ksinr 7153, 11 Ö-TOPs, 5 mit
  vo0050-Link. Quelle: `https://session.melle.info/bi/si0057.asp?__ksinr=7153`,
  abgerufen 2026-08-11.
- `tests/fixtures/session_si0040_kalender.html`: Kalender
  August 2026 Melle (4 verlinkte Sitzungen). Quelle:
  `https://session.melle.info/bi/si0040.asp?__cjahr=2026&__cmonat=8&__canz=1&__cselect=0`.
- `tests/fixtures/session_si0040_kalender_kuenftig.html` — **neu**, Kalender
  September 2026 Melle: 7 Termine, **0** si0057-Links, ksinr nur im
  `yvcs.asp?key=`-Link. Quelle: `…__cjahr=2026&__cmonat=9&__canz=1&__cselect=0`,
  abgerufen 2026-08-11.
- `tests/fixtures/session_si0057_kuenftig_ohne_to.html` — **neu**, die
  Fehlercode-1104-Markerseite für ksinr 7154 (VA 01.09.2026). Quelle:
  `https://session.melle.info/bi/si0057.asp?__ksinr=7154`, abgerufen 2026-08-11.

### (d) Risiken

- ksinr künftiger Sitzungen kommt nur aus dem `yvcs.asp?key=`-Link — ein
  Layout-Detail, das SOMACOS ändern könnte; Fallback wäre Warten bis zur
  TO-Freigabe (dann normaler si0057-Link).
- Fehlercode-1104-Seite ist HTTP 200 → Markertext prüfen („Fehlercode: 1104"
  bzw. „SessionNet Fehlermeldung"), sonst zählt jede künftige Sitzung als
  Parse-Fehler.
- je Host ~3 Monatsabrufe + je verlinkter Sitzung 1 si0057-Abruf —
  moderat, aber im Kalender-Job drosseln (0,20 s wie im Stunden-Lauf).
- Mandanten-Eigenheiten gelten auch hier: Pfad-Präfix `/<kommune>/bi/` oder Masken
  ohne `/bi/` (Norden) aus `CITIES` übernehmen, nicht hart verdrahten.
- N-Teile auf anderen Portalen unverifiziert (Melle zeigt keine).

---

## Querschnitts-Erkenntnisse

1. **Überall dasselbe Muster:** künftige Termine sind früh sichtbar, die Tagesordnung kommt
   erst Tage bis ~3 Wochen vor der Sitzung. Jede Familie hat eine eigene „noch keine
   TO"-Markerseite mit HTTP 200: ALLRIS „Keine Information verfügbar", Session
   „Fehlercode: 1104", regisafe „Tagesordnungspunkte noch nicht vorhanden", OParl ein
   Meeting ohne `agendaItem`. Der Kalender-Job behandelt alle als Normalfall.
2. **Stabile source_id künftiger Sitzungen:** OParl nativ; ALLRIS über den vCalendar-Export
   (`UID:ALLRIS-Sitzung-<SILFDNR>`); Session über den `yvcs.asp?key=<ksinr>`-Link; regisafe
   nativ (`sitzungId`).
3. **Zwei Fallen:**
   - ALLRIS: `si018_r` trägt künftige Termine nur bis Monatsende und ohne SILFDNR → der
     Kalenderweg ist der vCalendar-Export (s. §2a).
   - OParl cc-eGov: agendaItems tragen **nie** `consultation`, Papers verlinken invers auch
     nicht (meeting/agendaItem = null) → Verknüpfung nur über exakten Betreff-Match, nicht
     über `vorlage_source_id`/`vorlagennummer` (s. §3b).
4. Nichtöffentliche TOPs zeigt real nur ALLRIS (maskiert, „N"-Präfix).
