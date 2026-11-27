# Storyalarm

Reiter „Storyalarm“ (`/storyalarm`): Funde in den Ratsunterlagen, die eine Geschichte sein
könnten, mit geprüften Zitaten, Verlauf, Akten und Fragen an die Pressestelle; Abo per Mail.
Die Auslöser und Negativfilter der Stufe 1 stehen in `storyalarm_signale.py` (Familie A:
Abstimmungen aus `beschluss-status.json`; Familie B: Text der Sidecars), die Kategorien und
Signalnamen in `storyalarm_katalog.py`. Dieses Dokument beschreibt den Vertrag zwischen den
Stufen, Objekten und Ausgabewegen.

**Ab Werk ohne Abdeckung, Kommunen per Konfiguration.** `STORYALARM_SLUGS` ist per Default leer, damit ist der Nachtpass aus; `storyalarm_katalog.ABDECKUNG` (Gebiet → Slugs) ist leer. Wer den Storyalarm betreibt, trägt die Slugs am Job (`STORYALARM_SLUGS`) und das Gebiet in `ABDECKUNG` ein und erzeugt danach die Frontend-Kopie neu (`python3 storyalarm_katalog.py`). Die CLI `storyalarm.py` verlangt `--slug` oder `STORYALARM_SLUGS`.

## Drei Stufen

| Stufe | Was | Wo |
|---|---|---|
| 1 Nachtlauf | deterministische Auslöser erzeugen **Kandidaten** im Journal je Kommune; kein Modell | Pass im `-fulltext-rebuild`-Job nach dem DB-Upload |
| 2 Recherche-Agent | macht aus jedem Kandidaten einen **Fund** oder verwirft ihn; Werkzeuge gegen FTS-DB, Sidecars, Index; jede Aussage mit Zitat, das `pruefe_dossier` im Sidecar findet | Nachtlauf: OpenAI `storyalarm_recherche` (`gpt-6-sol`/`high`); Rückblick: Claude Code lokal, dieselben Werkzeuge und dieselbe Prüfung |
| 3 freie Tiefensuche | später, nach der Messung | |

**Stufe 1** (`storyalarm.py`, `storyalarm_signale.py`): Koalitionsbruch nur für Mehrheitsgruppen,
die mit Gültigkeitszeitraum in `storyalarm_gruppen.REGISTRY` stehen (nach der Konstituierung eines
neuen Rats nachtragen, bis dahin aus); Abweichler gegen die heutige Fraktion aus `personen-index`,
nicht die zum Sitzungsdatum; ohne Fristaufträge (B6).

**Stufe 2** läuft über die Responses-API (`storyalarm_laufzeit_openai`), weil `gpt-6-sol` mit
`reasoning_effort` Function-Tools in Chat Completions ablehnt; das Key-Failover bleibt
(`openai_client.post_chat(url=…)`). Gemessen 0,25 bis 0,40 $ je Recherche zum Listenpreis,
rund zwei Minuten; Tokenbudget je Recherche `STORYALARM_RECHERCHE_MAX_INPUT_TOKENS` (Prod 250.000).
Verdrahtung: `storyalarm.run_stufe2` im Nachtlauf-Hook direkt nach Stufe 1.

Ein Kandidat wird nie ohne Stufe 2 ausgeliefert. Kandidat ≠ Fund: Dedup gegen bestehende
Funde läuft über gemeinsame `vorlage_id` in `anker`/`akten` (`zuordnung`); ein zugeordneter
Kandidat erzeugt keinen zweiten Fund, er zählt als Treffer in der Messung gegen die Testseite.

## Objekte (privater Bucket `example-ratsmonitor-private`, Prefix `storyalarm/`)

Privat, weil ein Fund ein KI-formuliertes Urteil über benannte Personen unter dem Namen der Redaktion ist.
Pipeline schreibt als App-SA über die bedingte Bindung `storyalarm-prefix`
(`setup_storyalarm_iam.sh`), das Frontend mit `FEEDBACK_GCP_SA_KEY`.

| Key | Inhalt | Schreibweise |
|---|---|---|
| `storyalarm/funde/<slug>/<fund_id>.json` | Fund (Schema unten) | create-only; neue Fassung: alte nach `archiv/`, dann CAS |
| `storyalarm/archiv/<fund_id>/<fassung>.json` | alte Fassungen | create-only |
| `storyalarm/index/<slug>.json` | `{v, slug, stand, funde: [Index-Eintrag]}` | CAS, additiv; Eintrag wird ersetzt, nie entfernt |
| `storyalarm/verweise.json` | `{v, stand, vorlagen, personen, gremien, sitzungen: {id: [fund_id]}}` für die Querverweise | CAS, aus dem Index abgeleitet |
| `storyalarm/zustand/<slug>.json` | Journal Stufe 1: `kandidaten`, `abstimmungen` (Schema ohne `funde`) | CAS, reiner Mutator |
| `storyalarm/gescannt/<slug>.json` | Inkrement-Schlüssel `{docids, belege}` | CAS, additiv |
| `storyalarm/stand.json` | letzte 30 Läufe mit Zählern | CAS |
| `storyalarm/nutzer/<schlüssel>.json` (HMAC der Adresse, § Nutzerzustand) | Merkliste, Urteile, zuletzt besucht | CAS (`ifGenerationMatch`) |
| `storyalarm/messung/<datum>.json` | Abdeckung der Testseiten-Funde durch Stufe 1 | unbedingt |

Reihenfolge beim Veröffentlichen (`storyalarm_store.veroeffentliche`): Fund-Detail, dann
Index, dann Verweise. Ein Fund ohne Indexeintrag oder Verweis heilt der nächste Nachtlauf
(`index_heilen` je Kommune am Ende von `run_stufe2`, Zähler `index_geheilt`); ein Retry von
`veroeffentliche` gleicht die Verweise auch bei unverändertem Index ab.

## Fund (`v: 1`)

```json
{
  "v": 1, "id": "f-3a9c1e0b7d42", "slug": "melle", "gebiet": "osnabrueck",
  "herkunft": "testlauf|rueckblick|nachtlauf|tiefensuche", "testlauf_nr": 2,
  "bestand": true,
  "kategorie": "geld", "signale": ["kostensprung"],
  "staerke": "stark|mittel", "staerke_begruendung": "…",
  "titel": "…", "kurz": "≤ 220 Zeichen", "kennzahl": "+87 % seit 2019",
  "befund": "…",
  "ereignis_am": "2026-09-29", "gefunden_am": "2026-09-21",
  "anker": {"vorlage_ids": ["melle:12345"]},
  "belege": [{"nr": 1, "zitat": "…", "quelle": "01/2025/0123, Beschlussvorlage vom 30.04.2025",
              "hinweis": null, "gruppe": null, "vorlage_id": "melle:12345",
              "docid": "…", "pdf_url": "https://…", "geprueft": true}],
  "verlauf": {"art": "kosten|zaehlung|quote", "einheit": "EUR|anzahl|prozent", "titel": "Gesamtkosten",
              "punkte": [{"datum": "2021-04-20", "wert": 5343000, "label": "Baubeschluss",
                          "vorlage_id": "…", "status": "beschlossen|kenntnis|beantragt|zitiert", "beleg_nr": 1}],
              "referenz": {"wert": 5343000, "label": "beschlossene Summe", "rolle": "ausgang|vergleich"}},
  "kontext": [{"art": "absatz", "text": "…"},
              {"art": "tabelle", "titel": "", "spalten": ["Stand", "Quelle", "Betrag"], "zeilen": [["…"]]}],
  "offen": [{"text": "…", "frage_pressestelle": "…",
             "abwesenheit_geprueft": {"behauptung": "…", "abfrage": "…", "treffer": 0, "geprueft_am": "…"}}],
  "akten": [{"datum": "…", "rolle": "vorlage|protokoll|anfrage|antrag|anlage|bericht|sitzung",
             "titel": "…", "vorlage_id": null, "sitzung_id": null, "pdf_url": null}],
  "beteiligte": [{"art": "person|fraktion|gremium|institution", "name": "…", "person_id": null,
                  "gremium_id": null, "rolle_text": "…", "zitat": "…"}],
  "erzeugt": {"stufe": 2, "laufzeit": "parser|claude|openai", "modell": "…", "am": "…", "prompt_version": 1},
  "pruefung": {"belege_gesamt": 5, "belege_verworfen": 0, "qualitaet": "voll|eingeschraenkt"},
  "zuordnung": {"bestaetigt_durch": []},
  "fassung": 1, "erstellt": "…", "aktualisiert": "…"
}
```

- **Ids sind deterministisch.** Import: `f-` + `sha1("testlauf|<slug>|<nr>")[:12]` (Nummer in
  Reihenfolge der Testseite, erst die ausführlichen, dann die Kurzliste). Sonst `f-` +
  `sha1(slug|hauptsignal|kleinste anker-vorlage_id)[:12]`. `isValidFundId`: `^f-[0-9a-f]{12}$`.
- **`bestand: true`** für `testlauf` und `rueckblick`: nie gemailt, nie „neu seit deinem Besuch“.
  `gefunden_am` steht trotzdem am Fund (Testlauf: Tag des Imports; Rückblick: Einspieltag).
- **Zitatprüfung ist `beschluss_prompt.ist_woertlich`**, gekapselt in
  `storyalarm_fund.pruefe_dossier`, für Import, Rückblick und Nachtlauf gleich. Ein Beleg ohne
  Treffer fällt raus (`belege_verworfen`); Verlaufspunkte, Tabellenzeilen und Personen ohne
  überlebenden Beleg fallen mit (Tabellen über `beleg_nrs`). Ausnahme Import der Testseite
  (`ungeprueft_behalten`): ihre Zitate wurden im PDF gelesen, ein Beleg ohne Treffer im
  Sidecar bleibt mit `geprueft: false` und steht in `fehlt.json`. Eine Person erscheint nur mit wörtlichem Satz, der ihren
  Nachnamen trägt. Abwesenheitsaussagen nur mit `abwesenheit_geprueft`, sonst die Form „In den
  ausgewerteten öffentlichen Unterlagen findet sich dazu nichts“.
- **Ein verfehlter Beleg verwirft den ganzen Fund** (Stufe 2 und Rückblick, nicht der Import):
  Titel, kurz und Befund können darauf ruhen, also `verworfen_grund` „Beleg verfehlt: Nr. …“; der
  Nachtlauf lässt den Kandidaten dann bis `MAX_VERSUCHE` offen (`storyalarm_fund.wiederholbar`).
- **Ein Personenname in Titel, kurz oder Befund braucht einen geprüften Beleg:** steht der Nachname
  einer Person aus `beteiligte` dort als Wort, aber in keinem geprüften Belegzitat, fällt der Fund
  („Name ohne Beleg: …“, ebenfalls wiederholbar).
- **Grafik und Schlagzeile erzählen dieselbe Geschichte.** Nennen `titel` oder `kennzahl` „von X
  auf Y“, prüft `pruefe_dossier` (`storyalarm_fund.von_auf`), dass der Verlauf X und Y zeigt, als
  Punkt oder als `referenz`; sonst fällt der Verlauf (`entfallen.verlauf_widerspricht_titel`). Steht
  X nur in der Referenz, wird sie `rolle: "ausgang"`: die Fundseite beginnt die Tabelle mit ihr und
  führt die gestrichelte Linie von der Achse bis zum ersten Punkt. `vergleich` (Grenze, Ziel,
  Summe, Default) läuft über die ganze Breite und bleibt aus der Tabelle. Anlass: ein Titel
  „von X auf Y Mio.“, dessen Grafik beim Höchststand begann und nur eine Senkung zeigte.
- **Auslassungszitate („[…]“) gelten nur in Reihenfolge:** die Stücke stehen in derselben
  normalisierten Textfassung hintereinander, je höchstens 400 Zeichen nach dem Ende des vorigen
  (`AUSLASSUNG_MAX_ABSTAND`, drei bis vier Sätze), sonst nähte das Zitat zwei Aussagen zusammen.
- **Abwesenheitsnachweis nur aus einer vollständigen Suche:** `suche` filtert den Zeitraum in SQL
  vor der Zählgrenze, und nur ein Protokolleintrag mit `treffer: 0`, `gekappt: false` und
  `vollstaendig: true` trägt `abwesenheit_geprueft`.
- **`vorlage_id` hat die Form `<slug>:<Vorlagen-Id des RIS>`** (`melle:12345`), aufgelöst
  aus der Vorlagennummer über den Index, nie geraten; die Rohnummer steht in
  `anker.vorlagennummern`.
- **`kategorie` steht am Fund.** Für neue Funde liefert `storyalarm_katalog.kategorie(signale)`
  den Vorschlag; der Import übernimmt die Gruppierung der Testseite.
- **Nichts wird gelöscht.** Eine verworfene Fassung bleibt im Archiv.

Index-Eintrag: `{id, slug, gebiet, kategorie, signale, staerke, titel, kurz, kennzahl,
ereignis_am, gefunden_am, bestand, herkunft, belege_n, pressefragen_n, person_ids, vorlage_ids,
gremium_ids, sitzung_ids, satz}` (`satz` = wörtlicher Abstimmungssatz bei Personen-Signalen).

## Katalog

`storyalarm_katalog.py` ist die eine Quelle für Kategorien, Signal-Labels, Fallback-Fragen und
die Abdeckung (`ABDECKUNG`: Gebiet → Slugs). Das Frontend liest die erzeugte Kopie
`frontend/lib/storyalarm-katalog.json`; nach jeder Änderung `python3 storyalarm_katalog.py`,
`test_storyalarm_katalog` schlägt sonst fehl. Formulierungen im Frontend (Etiketten, Leer-Texte,
Leiste zur Abdeckung, KI-Etikett, Datumstexte) stehen nur in `frontend/lib/storyalarm.ts`.

## Nutzerzustand

`storyalarm/nutzer/<schlüssel>.json`: `{v, zuletzt_besucht, funde: {fund_id: {gemerkt?, urteil?:
{wert: trifft_zu|kein_fund|bekannt, am, weg: ansicht|mail}}}, wuensche?: {gebiet: {am, bescheid}}}`.

`wuensche` (seit 2026-10-12) hält fest, für welche Gebiete jemand „Bescheid, wenn es den
Storyalarm hier gibt“ gewünscht hat. Geschrieben nur von `/api/kommune-wunsch` nach dem Versand
(`kommune-wunsch.wunschVermerk`), additiv: ein Gebiet behält sein erstes Datum, ein Bescheid wird
nie zurückgenommen; `/api/storyalarm/mein` nimmt diese Änderung nicht an. Die Leiste über den
Funden zeigt daraus nach dem Neuladen und auf jedem Gerät „Vorgemerkt“ statt des Knopfs, nennt
andere vorgemerkte Gebiete und hakt sie im Formular fest an (`storyalarm.wunschStand`). Ein
Wunsch in der Rückgängig-Frist geht beim Verlassen der Seite trotzdem raus (`pagehide`, fetch mit
keepalive).

Der Schlüssel ist `hex(HMAC-SHA256(ANALYTICS_PSEUDONYM_SECRET, "storyalarm-nutzer:" + email
klein))`, nie ein bloßer SHA-256 der Adresse: er steht im Rückmelde-Token (Feld `h`) und damit in
jeder geloggten Mail-URL, und eine Redaktionsadresse ließe sich aus einem ungesalzenen Hash per
Wörterbuch zurückrechnen. Zwillinge: `analytics_pseudonym.storyalarm_nutzer_schluessel` (Python,
Token) und `nutzerSchluessel` in `frontend/lib/storyalarm-nutzer-store.ts` (Store), Golden-Vektor
identisch in `test_analytics_pseudonym.py` und `storyalarm-nutzer-store.test.ts`. Ohne Secret gibt
es keinen Schlüssel (kein Rückfall); ein Secret-Wechsel verwaist alle Nutzerdateien. Schreiber: `/api/storyalarm/mein`
und `/api/storyalarm/rueckmeldung` (Mail ohne Login, signiertes Token nach dem Muster
`analytics_pseudonym.klick_token` / `frontend/lib/analytics/klick-token.ts`; geschrieben wird
nur bei echter Navigation, Link-Scanner bekommen eine Bestätigungsseite). „kein Fund“ und
„bekannt“ dimmen den Fund nur für diese Person.

## Abo `typ: "storyalarm"`

```json
{"id": "…", "typ": "storyalarm", "titel": "Storyalarm", "email": "…", "aktiv": true, "erstellt": "…",
 "gebiete": ["osnabrueck", "friesland"], "kategorien": ["geld", "aufsicht", "vorhaben", "abstimmungen", "personen"],
 "nur_stark": false, "takt": {"art": "sofort"},
 "zustellung": {"geliefert": {"f-…": "…"}, "letzte_zustellung": null}}
```

`takt` sonst `{"art": "woche", "wochentag": 1, "stunde": 8}` (1 = Montag, Stunde 6 bis 20,
Europe/Berlin). Ein Abo je Adresse. `gebiete` sind GebietKeys; ein Gebiet ohne Abdeckung darf
drinstehen und liefert, sobald `ABDECKUNG` es aufnimmt. Wer ein solches Gebiet wählt, legt im
selben Speichern einen Wunsch an (`/api/kommune-wunsch`, `quelle: "storyalarm"`).
Zustellung: Job `ratsmonitor-storyalarm-lauf` (`storyalarm_abo_lauf.py`), stündlich 6 bis
20 Uhr; `sofort` geht ab 7 Uhr, sobald neue Funde mit `bestand: false` da sind; `woche` im
gewählten Slot. Vermerk erst nach Versand, Kill-Switch `STORYALARM_ABO_SUPPRESS`.
`abo_lauf.py` und `abo_gremien_lauf.py` überspringen den Typ.

Umsetzung (2026-10-12): Regeln rein in `abo_storyalarm.py` (Eingaben, `faellig`, `neue_funde`,
`merke_geliefert`), Endpunkte in `abo_service.py`, Mail `storyalarm_mail.py`, Lauf
`storyalarm_abo_lauf.py`, Setup `setup_storyalarm_lauf_job.sh`; Frontend `lib/abo-storyalarm.ts`,
Dialog `app/storyalarm/components/StoryalarmAboKnopf.tsx`, Kachel auf /abos.

- **Endpunkte** (Token-Pflicht): `POST /abo-storyalarm` (409 mit dem laufenden Abo; ein
  pausiertes wird mit den neuen Einstellungen wieder aktiv und behält `geliefert`),
  `POST /abo/<id>/storyalarm` (Teiländerung `gebiete`, `kategorien`, `nur_stark`, `takt`, dazu
  `aktiv` für „Abo beenden“ und sein Rückgängig). Löschen nur mit Anmeldung. `GET /abos` liefert
  statt `geliefert` nur `geliefert_n`. Protokoll: `storyalarm_abo_angelegt`,
  `storyalarm_abo_geaendert` (nach PostHog geht nur die Änderung).
- **Abbestellen** über den Abmeldelink v2 (`abo_mail.abbestell_token_v2`): nur die Besitzerin,
  das Abo wird pausiert (`aktiv: false`).
- **Neu für die Mail** heißt zusätzlich: `gefunden_am` ab dem Tag des Abos (Berlin), nach einer
  Wiederaufnahme oder einem geweiteten Filter (Gebiet oder Kategorie dazu, „nur stark“ aus) ab
  diesem Tag (`zustellung.ab`, `abo_storyalarm.mit_starttag`). Sonst brächte die nächste Mail jeden
  früheren Nachtlauf-Fund der neuen Klasse.
- **Lauf**: Fund-Details nur für die gezeigten Funde (Zitat), best effort; `--an` ist ein Testlauf
  unabhängig vom Takt; `--dry-run --html-ordner DIR` legt die Mail als HTML ab. Lokal
  (`ABO_STORE=lokal`) liest er `<Ordner der Abos>/storyalarm/index/<slug>.json`.
- **Analytics**: Abo-Art `storyalarm` in `analytics_rollup.ABO_ARTEN` (Bestand, Versand,
  Klick-Art), Versand-Journal `storyalarm-abo-lauf`, Mail-Archiv-Art `storyalarm`.

## Ausgabewege

Liste `/storyalarm`, Fundseite `/storyalarm/[fund]`, Mail, Hinweis auf Vorlagenseite,
Personendossier, Gremium, Sitzung, Kasten auf Heute. Alle lesen über
`frontend/lib/storyalarm-data.ts` (Mail: `storyalarm_mail.py` über den Index) und formulieren
über `frontend/lib/storyalarm.ts`. Wer einen weiteren Weg baut, trägt ihn hier ein.

## Betrieb

Bremsen am Job (Code-Default aus): `STORYALARM_RECHERCHE_MAX_PRO_LAUF` (0 = Stufe 2 aus),
`STORYALARM_BUDGET_USD_MONAT`, `STORYALARM_MAX_LAUFZEIT_SEC`, `STORYALARM_MAX_ALTER_TAGE`,
`STORYALARM_SLUGS`, `STORYALARM_MAX_FUNDE_MAIL`, `STORYALARM_ABO_SUPPRESS`.
Deadman: `HC_PING_STORYALARM` (Nachtpass, in `pingwache.REBUILD_PINGS`) und
`HC_PING_STORYALARM_ABOS` (Zustell-Job). Leer-Signale: `storyalarm.lauf_gesund`
(Parser-Kollaps, Recherchen alle verworfen, Kandidatenstau, Index nicht schreibbar).

Betriebsbeispiel: Nachtlauf mit Stufe 2 (Deckel 2 je Nacht, 40 $ im Monat), Zustell-Job
stündlich 6 bis 20 Uhr. Rückblick-Rezept: `docs/runbook.md`; Jobs und Env: `docs/infra.md`.
