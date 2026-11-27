# Nutzungs-Analyse (v2): Roh-Event-Journal, Pseudonyme, nächtlicher Rollup

> Gilt seit dem Umbau 2026-08-24. Die Vorgänger-Fassung (anonyme Enum-Zähler in
> `analytics/daily/`, CAS-Merge je Request, gebucketete Verweildauer) ist
> vollständig ersetzt. Diese Datei ist die Betriebs- und
> Instrumentierungs-Anleitung; die Pipeline-Seite steht in `../docs/analytics.md`.

## Wozu das Ganze

Vier Zielmetriken, an denen sich der Nutzen für eine Redaktion messen lässt:

1. **WAU** — wöchentlich aktive Redakteure.
2. **Aktive Arbeitszeit** im Tool (sichtbare Zeit, nicht offene Tabs).
3. **Funnel** besucht → gearbeitet → abonniert.
4. **Recherche-Output** — Suchen, geöffnete PDFs, Profile, Neu-Zusammenfassungen, Abos.

Dazu Kommunen-Abdeckung, Wiederkehr-Rhythmus, Archiv-Tiefe (als Zahlenbasis
fürs geplante 12-Jahres-Archiv) und die Erstlogin-Kurve.

**Warum die alte Fassung das nicht konnte:** Sie zählte anonym in ein
Tages-Aggregat. Ohne Nutzerbezug gibt es kein „wie viele Personen" und kein
„kommt derselbe wieder"; und ein Aggregat beantwortet nur die Fragen, für die es
gebaut wurde. Jede Frage, die vorher niemand bedacht hatte, war rückwirkend
unbeantwortbar.

## Der Weg der Daten

```
Browser (Tracker)     ──POST /api/nutzung────▶ Vercel  ──▶ analytics/journal/<tag>/<zeit>-<uuid>.json
Browser (Suche)       ──GET /search?…&nk=────▶ -search ──▶ analytics/journal/…  (quelle: search)
Browser (Suchbegriff) ──POST /api/suchbegriff▶ Vercel  ──▶ abos/protokoll/…     (Klartext, pseudonym)
Abo-Dienst (Flask)    ── abo_protokoll ──────────────────▶ abos/protokoll/…
abo_lauf (täglich)    ── Versand-Event ──────────────────▶ analytics/journal/…  (quelle: abo-lauf)
Mail-Klick            ──GET /api/klick?t=────▶ Vercel  ──▶ analytics/journal/…  (quelle: mail) ──302──▶ Ziel

Rollup-Job (4:45)     ── liest journal + abos/abos.json ─▶ analytics/rollup/tage/<tag>.json
                                                         ─▶ analytics/rollup/bestand/<tag>.json
                                                         ─▶ analytics/nutzer/<pseudonym>.json
/statistik            ── liest rollup/* + journal/<heute> (Live-Nachschlag)
/statistik/protokoll  ── liest abos/protokoll/*
```

Alles Personenbezogene liegt ausschliesslich im **privaten** Bucket
`example-ratsmonitor-private`. Der public-read Daten-Bucket bleibt unberührt.

## Pseudonyme

```
pseudonym = hex(HMAC-SHA256(ANALYTICS_PSEUDONYM_SECRET, "pseudonym:" + normiere(email)))[:16]
```

- Gerechnet wird **serverseitig aus der `rm_user`-Session**. Der Client sieht das
  Secret nie und kann seine Identität nicht behaupten.
- Es gibt **keine gespeicherte Zuordnungstabelle**. Auflösen geht nur lokal:
  `ANALYTICS_PSEUDONYM_SECRET=… ./.venv/bin/python analytics_aufloesung.py --wer <hash>`
  (Wörterbuch-Abgleich gegen `abos/abos.json` plus optionale Kandidatenliste).
- **Keine Weboberfläche zeigt je einen Namen neben einer Nutzungszahl** — auch
  `/statistik` nicht, obwohl sie hinter dem Admin-Passwort liegt.
- Zwillings-Implementierung: `frontend/lib/analytics/kennung.ts` (Node-only!) und
  `analytics_pseudonym.py`. Ein Golden-Vektor in beiden Testdateien hält sie
  deckungsgleich.
- **Ein Secret-Wechsel wechselt ALLE Identitäten** und bricht Kohorten,
  Erstlogin-Kurve und Wiederkehr-Rhythmus ab. Das Secret ist so dauerhaft wie
  die Daten; eine Rotation ist bewusst nicht vorgebaut.
- Dasselbe Secret signiert über Domain-Präfixe auch die Such-Kennung
  (`"kennung:"`) und das Mail-Klick-Token (`"klick:"`). Drei Secrets wären
  betrieblich nicht handhabbar; die Präfixe verhindern, dass ein Artefakt der
  einen Verwendung in der anderen gilt.

## Ein neues Feature instrumentieren

### Fall A: neue Seite oder Route

**Nichts tun.** `UsageTracker` erfasst jeden Pfadwechsel automatisch,
Seitenaufrufe und Verweildauer zählen ab dem ersten Deploy.
`lib/analytics/registry.test.ts` wird rot und nennt dir den einen nötigen
Handgriff: Label in `SEITEN_REGISTRY` eintragen (oder das Segment in
`SEITEN_AUSGENOMMEN` aufnehmen, wenn es keine Seite ist). Bis dahin erscheint
die Route auf `/statistik` als `unbekannt: <segment>` — sie zählt also, sie
heisst nur noch nicht.

### Fall B: neue Nutzer-Aktion (Knopf, Dialog, Aktion)

```ts
// 1. Call-Site (Client-Komponente): ein Aufruf, fire and forget, wirft nie.
import { trackFeature } from "@/lib/analytics/tracker";

function onExportClick() {
  doExport();
  trackFeature("export_erstellt", { format: "csv" });
}
```

```ts
// 2. Registry-Eintrag in lib/analytics/registry.ts:
export_erstellt: { label: "Export erstellt", arbeit: true, detail: ["format"] },
```

3. Fertig. Kein Server-Code, keine Schema-Migration, kein Rollup-Deploy: die
   Route nimmt den Namen an (offene Welt), der Rollup zählt ihn, `/statistik`
   zeigt ihn mit Label. Einzige Ausnahme: ein Eintrag mit `arbeit: true` gehört
   auch in den Python-Spiegel `analytics_hogql.ARBEIT_FEATURES` (Stempel
   `arbeit` im PostHog-Export, Funnel „gearbeitet"); fehlt er dort, werden der
   Paritätstest in `test_analytics_hogql.py` und sein Vitest-Spiegel in
   `lib/analytics/registry.test.ts` rot (der läuft in jedem `pnpm build`).

Kommt das Ereignis aus einer **Server**-Komponente (nur dort ist z.B. der
Dokument-Key bekannt), rendere `app/components/TrackeEreignis.tsx` — sie feuert
genau einmal je Mount. Vorbild: `app/pdf/page.tsx`.

Fertige Melder für wiederkehrende Fälle liegen in `lib/analytics/call-sites.ts`
(`meldePdfGeoeffnet`, `meldeBeobachtung`, Abos, Kalender), für den
Explorer in `lib/analytics/explorer-meldung.ts`, für die Mandatsträger-Seite
in `lib/analytics/mandatstraeger-meldung.ts` (Filter mit `weg`, Kacheln, eigene
Ansichten, Kopieren/CSV, Ratsansicht; das Suchfeld meldet erst nach 1,5 s Ruhe)
und für den Rest der Oberfläche in `lib/analytics/oberflaeche-meldung.ts`
(Kontakt im Dossier, Gebietswahl, Themen-Filter, PDF-Suche, Dossier-Reiter,
Heute, Kommunen-Wunsch) — sie halten den Diff an vielbesuchten Dateien auf
eine Zeile.

### Was die Tests erzwingen, und der Ausweg `// analytics: <Grund>`

Drei Prüfungen in `lib/analytics/` laufen in jedem `pnpm build`, auch auf
Vercel; schnell einzeln: `pnpm exec vitest run lib/analytics` (unter 1 s).

- **Abdeckungs-Scan** (`abdeckung.test.ts`): jede `.tsx` unter `app/` und
  `lib/` mit Interaktions-Merkmal (`onClick=`, `onSubmit=`, `onChange=`,
  Tastatur- und Zeiger-Handler, `navigator.clipboard`, `download`,
  Kalender-Link) importiert einen Melder
  (`tracker`, `call-sites`, `ladezeit`, `*-meldung`, `TrackeEreignis`) und ruft
  jeden importierten auch auf. Meldet die Datei bewusst nichts, trägt sie oben
  `// analytics: <Grund>` (in den ersten fünf Zeilen), der Grund in einem Satz und konkret: wer stattdessen
  meldet („die Auswahl meldet gebiet-client (gebiet_geaendert)") oder warum es
  nichts zu zählen gibt („nur Auf- und Zuklappen, Autocapture reicht").
  Admin-Ordner stehen mit Grund in `AUSNAHMEN`. Der Kommentar gilt für die
  ganze Datei: wer einer kommentierten Datei eine echte Funktion hinzufügt,
  baut einen Melder ein und passt den Kommentar an.
- **Gegenrichtung** (`registry.test.ts`): jeder `FEATURE_REGISTRY`-Eintrag hat
  eine Meldestelle (`trackFeature`, `<TrackeEreignis name>`, Journal-Ereignis
  einer API-Route oder eines Python-Dienstes), und jeder exportierte `melde*`
  aus `call-sites.ts`, `ladezeit.ts` und `*-meldung.ts` wird außerhalb von
  `lib/analytics/` aufgerufen. Ein Eintrag ohne Meldestelle ist Altlast
  (entfernen) oder ein beim Umbau verlorener Aufruf (wieder einbauen).
- **Parität** (`registry.test.ts`): `arbeit: true` deckt sich mit
  `analytics_hogql.ARBEIT_FEATURES`.

Grenze: Fällt in einer Datei mit mehreren Melder-Aufrufen einer weg, bleibt
der Scan grün. Das fängt nur der Blick in den Diff.

**Stop-Hook.** `.claude/hooks/analyse-erinnerung.py` (Einstellung in
`.claude/analyse-erinnerung.json`) merkt sich je Auftrag den Stand des Repos.
Hat eine Sitzung Dateien unter `frontend/app/` oder `frontend/lib/` (`.tsx`)
geändert, läuft beim Turn-Ende der Analytics-Vitest; ist er rot oder wurde
nichts an der Analyse geändert (`lib/analytics/`, diese Datei, die
PostHog-Skripte), blockiert der Hook einmal je Auftrag mit einer Erinnerung.
Dann nachziehen, oder in einem Satz begründen, warum nichts zu erfassen ist.

Ein Bereich mit eigenen Ereignissen bekommt zusätzlich eine Kachel in
`posthog_dashboard.py` (Muster „Mandatsträger-Seite: Aktionen"); die Liste
„Feature-Nutzung im Zeitraum" zeigt nur Namen, nicht die Details.
`filter_used` trägt dort das Detail `{filter, aktion}`: `filter` ist die ART
des Filters aus dem Enum `FILTER_ARTEN`, nie sein Wert (ein Gremiumsname wäre
Rechercheinhalt), `aktion` ist `setzen` oder `zuruecksetzen`. Ein neuer Filter
im Explorer braucht einen Eintrag in `FILTER_ARTEN` und, als Rubrik der
Filterleiste, in `RUBRIKEN`.

### Die Regel für `detail`

**Nur IDs und Enums**: Dokument-Key, Kommune-Slug, Personen-Id, feste Wörter.
**NIEMALS Freitext, niemals Suchbegriffe oder Query-Werte mit Nutzereingaben.**
Wer Freitext braucht, will das Protokoll (`lib/protokoll/store.ts`), nicht das
Journal. Die Trennung ist Absicht und ist die Zusage, die das Zählwerk gibt.

Der Tracker schneidet die Query von jedem Pfad ab, und `validate.ts` tut es auf
dem Server noch einmal — doppelter Boden, weil ein Fehler an einer Stelle keine
Datenschutz-Zusage brechen darf.

### Fall C: neues serverseitiges Ereignis (Job, Mail, Dienst)

Ein Journal-Objekt schreiben. TS: `schreibeJournalEvent` aus
`lib/analytics/journal-store.ts`. Python: `analytics_journal.sicher_schreibe`.
Quelle sinnvoll benennen; der Rollup zählt unbekannte Quellen mit.

## Was gemessen wird und was nicht

### Verweildauer

Der Tracker hält eine Segment-Uhr. `hidden` schliesst ein Segment und flusht
sofort, `visible` öffnet ein neues, jeder Pfadwechsel schneidet. Jedes Segment
trägt genau eine Seite. Rohe Millisekunden gehen ins Journal; die Verteilung
rechnet der Rollup.

**Akzeptierte Ungenauigkeiten:**

- **Zwei nebeneinander gestellte FENSTER zählen doppelt.** Zwei Tabs im selben
  Fenster nicht, die sind nie gleichzeitig sichtbar.
- **Ein zugeklappter Laptop feuert `hidden` nicht zuverlässig.** Beim Aufwachen
  entsteht ein Riesen-Segment; der Rollup kappt jedes Einzelsegment auf 60 min
  und weist die Kappungen aus. Ohne diesen Deckel wäre „aktive Arbeitszeit" als
  Kennzahl nicht verteidigbar.
- **Ein Absturz kostet höchstens das offene Segment plus die ungeflushte Queue**
  (max. ~30 s). Das ist der Preis des Beacon-Modells.

### Suchen

Gezählt wird **im Such-Service**, nicht im Browser: die Volltextsuche läuft
direkt Browser → Cloud Run, an Vercel und an jedem Adblocker-Filter für die
App-Domain vorbei. Der Browser hängt dafür eine signierte Kennung `&nk=` an
(`/api/nutzung/kennung`, 24 h gültig); ohne gültige Kennung zählt der Dienst
anonym weiter. Das clientseitige `search_performed` ist entfallen — zwei Quellen
für dieselbe Zahl wären eine Doppelzählungsfalle.

Die Kennung reist als **Header** `X-Nutzungs-Kennung`, nicht im
Query-Parameter: Cloud Run schreibt `requestUrl` vollständig ins Log, und dort
stünde sonst je Suche der Begriff neben einem dekodierbaren Pseudonym — eine
Verknüpfung in einem dritten Speicher, den weder die Löschroutine noch die
Zusage oben abdeckt. Der CORS-Preflight kostet nichts: der Dienst antwortet mit
`Access-Control-Max-Age: 86400`, also einmal am Tag je Origin.

**Der Suchbegriff steht NIE im Journal.** Er läuft über `/api/suchbegriff` ins
Protokoll, und zwar erst, wenn er **fertig** ist: `lib/protokoll/such-melder.ts`
meldet nach 2 s Ruhe (`RUHE_MS`), bei Enter, beim Verlassen des Felds, beim
Klick in die Treffer oder beim Verlassen der Seite, je Begriff einmal (Groß/Klein
und Leerzeichen egal) und mit der Trefferzahl genau dieses Begriffs. Fehlt die
Trefferzahl noch, wartet die Meldung auf sie; kommt keine, entfällt sie. Die
Suche selbst bleibt live, nur die Meldung wartet. Bis 2026-09-29 ging jeder
Tipp-Zwischenstand ins Protokoll (65 von 94 Einträgen); diese Altdaten filtert
PostHog über `analytics_hogql.SUCHE` (`docs/analytics.md` § PostHog).

**`such_vorschlag`** (`meldeSuchVorschlag`, `arbeit: true`) zählt Klicks auf
die Vorschläge über der Trefferliste: „Vorlage öffnen" bei exakter
Vorlagennummer, „Gremium öffnen", „Nächste Sitzung". Detail `ziel`
(`vorlage` | `gremium` | `sitzung`) plus Kommune-Slug; der Suchbegriff steht
nur im Protokoll. Es beantwortet, ob die Navigationssuche den Umweg über die
Trefferliste erspart.

**Das Klartext-Protokoll ist der zweite, getrennte Strang** (`lib/protokoll/`,
Ansicht `/statistik/protokoll` hinter demselben Passwort-Gate wie `/statistik`,
filterbar nach Pseudonym): was Leute eingegeben haben und was sie
zurückbekommen haben. Themen-Monitoring-Ereignisse schreibt der Python-Abo-Dienst
(`abo_protokoll.py`), die Explorer-Suchbegriffe `POST /api/suchbegriff` — bewusst
eine **eigene** Route, nicht `/api/nutzung`. Ein Objekt je Ereignis unter
`abos/protokoll/<tag>/` im privaten Bucket, gedeckelt auf `MAX_EINTRAEGE` je
Seitenaufruf (ein Vorschau-Eintrag trägt die volle Trefferliste, 5–30 KB).
Zuordnung ist allein das **Pseudonym**; **keine IPs, auch hier nicht.**

**Bekannt und akzeptiert:** `suchen` liegt systematisch höher als die Zahl der
Protokoll-Begriffe. Der Dienst zählt jede Anfrage mit `q`, und der Explorer
sucht live (200 ms Entprellung) und fragt bei „Mehr laden" denselben Begriff
erneut. Die Zahl beantwortet also „wie oft wurde der Suchindex befragt", nicht
„wie viele verschiedene Recherchen gab es" — für Letzteres ist
`/statistik/protokoll` da.

### Mail

**Es gibt keine Öffnungsraten und keinen Pixel.** Apple Mail Privacy Protection
und der Gmail-Bildproxy laden Pixel maschinell vor, Outlook blockt Bilder per
Default. Eine „Öffnungsrate" wäre eine Mischung aus Phantom-Öffnungen und
Untererfassung, also eine Zahl, die nicht trägt. Gemessen
werden Klicks; die sind eine Untergrenze mit klarer Bedeutung.

**Zwei bekannte Verzerrungen der Klickzahl**, beide akzeptiert: ein Token
verfällt nie, ein weitergeleiteter Link kann also mehrfach klicken; und
Link-Scanner in Firmen-Mailsystemen (Outlook SafeLinks und Verwandte) rufen
GET-Links vorab auf. Die Zahl ist damit nicht mehr in jedem Fall eine reine
Untergrenze. Wer die Zahl berichtet, nennt diesen Satz mit.

`abo_mail.py` wickelt den Dokument-Link je Block in
`<basis>/api/klick?t=<token>`. Das Token ist HMAC-signiert (Ziel + Pseudonym +
Mail-Id) und trägt **kein Ablauf-Feld**: Redakteure klicken Alert-Mails auch
Wochen später an, und ein verfallenes Token wäre ein toter Link. Es schaltet
nichts frei — das Ziel liegt ohnehin hinter dem Login.

**Aufteilung nach Abo-Art (seit 2026-09-25).** Das Token trägt optional `a`
(`thema`/`person`); `/api/klick` schreibt es als `abo_art` ins Detail, nur wenn
es gesetzt ist. Der Rollup zählt `klicksMail.jeArt` (`unbekannt` = alte Tokens
ohne Art), `versand.mails_thema` usw. und im Bestand `nutzerMitThemenAbo` /
`nutzerMitPersonenAbo`. Tage und Snapshots von vor der Aufteilung tragen dort
Nullen bzw. leere Listen; `kennzahlen.mailKlicks` und `aboWachstum` setzen
deshalb `jeArtVollstaendig` nur, wenn die Teile das Ganze abdecken, und
`/statistik` zeigt die Aufteilung nur dann. `versand.empfaenger` ist nicht die
Summe der Art-Empfänger (wer beides abonniert hat, zählt gesamt einmal).

**Dritte Art `gremium` (seit 2026-10-08):** Gremien- und Sitzungs-Abos tragen
`a: gremium`, der Gremien-Lauf schreibt eigene `versand`-Objekte (bis zu zwölf am
Tag, `empfaenger` summiert sich dort je Lauf). Ausgewertet wird das nur in PostHog
(`docs/gremien-abo.md` § Analytics). `/statistik` kennt die Art bewusst nicht;
sobald eine Gremien-Mail oder ein Gremien-Abonnent im Zeitraum liegt, decken
thema und person das Ganze nicht mehr ab und die Seite blendet ihre Aufteilung
aus. Die Seite wird abgeschaltet, deshalb kein Umbau mehr dort.

**Vierte Art `storyalarm` (seit 2026-10-12):** Storyalarm-Mails tragen `a: storyalarm`,
der Zustell-Job `storyalarm-abo-lauf` schreibt eigene `versand`-Objekte, der Rollup zählt
die Art eigenständig (nicht als `thema`). Die drei Rückmeldeknöpfe der Mail laufen nicht
über `/api/klick`, sondern über `/api/storyalarm/rueckmeldung?t=<token>`
(`analytics_pseudonym.storyalarm_token`, Präfix `storyalarm:`): das Token trägt Fund,
Urteil, Pseudonym und den Dateischlüssel des Nutzerzustands, und der ist ein HMAC mit
eigenem Präfix `storyalarm-nutzer:` statt eines SHA-256 der Adresse, damit eine geloggte
Mail-URL ohne Secret nicht verrät, wer den Fund bekam. Geschrieben wird nur bei echter Navigation,
ein Link-Scanner bekommt die Bestätigungsfrage auf der Fundseite. Die Oberflächen-
Ereignisse (`storyalarm_fund_geoeffnet` mit `weg`, `_filter`, `_rueckmeldung`,
`_gemerkt`, `_kopiert`, `_abo`, `_wunsch`) melden `lib/analytics/storyalarm-meldung.ts`
und die Kachel „Storyalarm: Aktionen“ in `posthog_dashboard.py`.

## Eigen-Traffic

Drei Schichten:

1. **Client-Guard:** Der Tracker sendet nur bei
   `NEXT_PUBLIC_VERCEL_ENV === "production"`. Preview-Deploys und `next dev`
   senden nie. `NEXT_PUBLIC_NUTZUNG_DEV=1` ist der Notausgang, um den Tracker
   selbst lokal zu entwickeln. Der bestehende Opt-out (`?no-track`, geteilt mit
   Vercel Analytics) bleibt zusätzlich.
2. **Server-Ausschlussliste:** `ANALYTICS_AUSSCHLUSS_EMAILS` (Komma-Liste).
   `/api/nutzung`, `/api/suchbegriff`, `/api/nutzung/kennung` und der Callback
   prüfen die Session-Adresse direkt; der **Rollup** rechnet die Liste zusätzlich
   in Pseudonyme um, weil Such-Service- und Mail-Events ohne Vercel-Session
   entstehen und nur er sie alle sieht. Verworfene zählen im Aggregat unter
   `verworfen.ausgeschlossen` — Sichtbarkeit statt stiller Löschung.
   **Das Test-Konto der Browser-Abnahme** (`scripts/abnahme-cookie.mjs`, nur
   `abnahme-…@`-Adressen) steht fest im Code auf der Liste, unabhängig von der
   Env: `TESTKONTEN` in `lib/analytics/ausschluss.ts`, Zwilling in
   `analytics_pseudonym.py`. Am 2026-09-23 zählte es sonst als aktive
   Redakteurin.
3. **Leseweg:** Der Rollup deckt nur abgeschlossene Tage ab. Die
   Heute-Vorschau auf `/statistik` liest das Roh-Journal selbst, und das
   Nutzungs-Protokoll wird vom Python-Abo-Dienst beschrieben, der die
   Adress-Liste gar nicht kennt. Beide filtern deshalb beim Lesen über
   `ausgeschlossenePseudonyme()` aus `lib/analytics/ausschluss.ts`
   (`aggregiereHeute(tag, menge)` bzw. `ohneAusgeschlossene(eintraege, menge)`).
   Die Heute-Vorschau nennt die übergangene Objektzahl im Untertitel.
   **Wer einen neuen Ausgabeweg auf die Roh-Journale oder das Protokoll baut,
   muss diese Menge mitfiltern** — der Schreibweg allein hält Eigen-Traffic nur
   dort heraus, wo eine Vercel-Session existiert.
   Gefiltert wird dabei schon beim LADEN (`ladeJournalTag`, `ladeProtokoll`
   nehmen die Menge entgegen), nicht erst beim Zählen: sonst verbrauchten die
   eigenen Objekte das Deckel-Kontingent und verdrängten echte. Weil sich das
   erst nach dem Download entscheiden lässt, laden beide Wege in Runden nach —
   begrenzt durch `LESE_BUDGET` (Faktor 2), damit ein Tag voller Eigen-Traffic
   den Deckel nicht aushebelt. Was dabei wegfiel, nennt die Heute-Vorschau als
   Zahl im Untertitel.

## Sicherheit

- **`/api/klick` ist der einzige neue Pfad VOR dem Login-Gate.** Er ist ein
  Zwischenstopp: sein 302-Ziel läuft ganz normal in die Anmeldung samt
  `next=`-Rücksprung, und der Proxy nimmt die Query mit. Kein Open Redirect
  (Signatur UND `sicheresZiel`), keine gefälschten Klicks (ohne gültige Signatur
  kein Journal-Write), kein DoS-Hebel (höchstens ein GCS-Write je Request, und
  der nur bei gültiger Signatur).
- **`/api/nutzung/kennung` liegt HINTER dem Login** und liefert nur das eigene
  Pseudonym signiert.
- **Secret-Hygiene:** `ANALYTICS_PSEUDONYM_SECRET` erscheint nie im
  Client-Bundle (kein `NEXT_PUBLIC_`), nie in Logs, nie in Fehlermeldungen. Die
  Pseudonyme selbst gelten als personenbezogen (mit Secret auflösbar) und
  bleiben im privaten Bucket und auf der passwortgeschützten `/statistik`.
- **Deckel:** je Pseudonym und Tag 10.000 Batches (weich, In-Memory je Instanz —
  eine Schleifen-Bremse, keine Abrechnung), global 3.000 Batches je 10 min,
  Such-Service 500 Journal-Writes je Kennung und Tag, Body-Caps 64 KB
  (`/api/nutzung`) bzw. 4 KB (`/api/suchbegriff`). Alle Überläufe antworten
  still `200`, nie `500`, und mailen nicht: Last ist kein Bug.
- **Kein Lese-API.** Journal und Rollup sind ausschliesslich über `/statistik`
  (Admin-Passwort) und lokale Werkzeuge einsehbar. Es gibt bewusst keinen
  JSON-Endpunkt, der Aggregate ausliefert.

## Betrieb

- **Rollup-Job** `ratsmonitor-analytics`, Scheduler `45 4 * * *`
  Europe/Berlin (nach dem Fulltext-Rebuild um 3:00, vor dem Abo-Lauf um 6:30).
  Er verarbeitet alle Tage nach `analytics/rollup/stand.json` bis einschliesslich
  gestern — ein ausgefallener Lauf holt am Folgetag alles nach.
- **Deadman** „ratsmonitor – Analytics-Rollup", Grace 6 h,
  `HC_PING_ANALYTICS`. Der Erfolgs-Ping bleibt aus, wenn ein Tag nicht
  verarbeitet werden konnte ODER an einem **Werktag** null Events ankamen — das
  fängt den klassischen stillen Totalausfall („Job läuft sauber durch, aber der
  Client sendet seit dem letzten Deploy nichts mehr"). Null Events am Wochenende
  sind gesund; die Redaktion muss samstags nichts beweisen. Kein `/fail`-Ping
  (Projektregel: die Grace-Zeit ist die Toleranz).
- **Ein bis zwei Stunden Randunschärfe beim Protokoll.** Die Protokoll-Einträge
  liegen in UTC-Tagesordnern (`abo_protokoll.tagesordner`), das Tages-Aggregat
  rechnet in Europe/Berlin. Abo-Anlagen zwischen 0:00 und 2:00 Uhr Berliner Zeit
  landen deshalb im Aggregat des Vortags. Nachts, schmal, bewusst nicht
  begradigt — eine Umstellung des Protokoll-Schlüssels würde den bestehenden
  Bestand zerschneiden.
- **Ad-hoc-Auswertung statt Export.** Es gibt bewusst keine Berichtsseite und
  keinen CSV-Export. Für die Präsentation wertet Claude das Journal direkt aus
  dem Bucket aus — jede Frage über Events × Nutzer × Zeit × volle IDs ist damit
  beantwortbar, ohne dass irgendetwas vorgebaut sein muss. Genau dafür ist das
  Roh-Journal da; das Aggregat ist nur die bequeme Tagesansicht.

## Bewusst NICHT gebaut

Öffnungsraten/Pixel · Resend-Open-/Click-Tracking (dessen Redirects gefährdeten
die Deep-Link-Parameter) · Zeit-bis-Fund · Tageszeit-Profil ·
Alert-zu-Recherche-Kette · Adoptionsrate mit gepflegtem Nenner · k-Anonymität /
Mindestgruppengrösse · Scroll-/Lesetiefe im PDF-Viewer · Heartbeat-Verweildauer ·
clientseitige Session-Begriffe · Berichtsseite, CSV-/PDF-Export, Zugang für die
Redaktionsleitung · externe Tools als Wahrheit (Plausible, BigQuery; PostHog läuft
seit 2026-09-23 als zweite Ableitung, s. „PostHog-Browser-Skript") ·
Adblocker-Differenz-Messung · GCS-Lifecycle-Löschung · Secret-Rotation.

## PostHog-Browser-Skript (seit 2026-09-23)

Neben dem Journal läuft `posthog-js` (Autocapture, Rage-/Dead-Clicks, Fehler,
Session Replay mit maskierten Eingaben), weil möglichst viel erfasst werden soll,
um später auszuwerten. Wie das Journal nach PostHog kommt: `../docs/analytics.md`
§ PostHog. Sieben Dinge, die der Code nicht von selbst erzählt:

1. **Seitenaufrufe kommen weiter NUR aus dem Journal** (`capture_pageview: false`),
   sonst zählten sie doppelt. Die Brücke ist das Feld `sitzung`: der Tracker
   stempelt jedes Journal-Ereignis mit der PostHog-Session-Id
   (`registriereSitzungsquelle`), der Export macht `$session_id` daraus.
2. **Start nur nach `darfStarten`** (`lib/analytics/posthog-config.ts`). Einzige
   Ausnahme vom Ausschluss: das Test-Konto mit `?posthog-test` in der URL (für
   den Tab gemerkt). Dann trägt jedes Ereignis `testkonto: true`, und der
   Test-Filter des PostHog-Projekts („Filter out internal and test users",
   `testkonto` nicht gesetzt) blendet es aus. Ohne Schalter startet für das
   Test-Konto nichts. Sonst gilt: angemeldet
   mit Pseudonym, nicht auf der Ausschlussliste, kein Opt-out, Production. Pseudonym
   und Ausschluss liefert `/api/auth/me` (`nutzung`). Abmelden ruft `reset()`.
3. **Transport über `/kanal`** (`lib/analytics/kanal.ts`): `proxy.ts` schreibt den
   Pfad VOR dem Login-Gate auf `eu.i.posthog.com` um und nimmt das Cookie heraus,
   sonst reiste das Session-Token zu PostHog. Kein Wort aus Adblock-Listen im Pfad.
   `skipTrailingSlashRedirect` ist an, weil Next `/kanal/e/` sonst per 308 auf
   `/kanal/e` umleitete (zweiter Roundtrip je Ereignis); den Schrägstrich-Redirect
   aller übrigen Pfade macht seitdem `proxy.ts`.
4. **Automatisierte Browser zählen nicht:** posthog-js verwirft Ereignisse bei
   `HeadlessChrome` bzw. `navigator.webdriver`. Eine agent-browser-Abnahme sieht
   deshalb keine Anfragen an `/kanal/i/v0/e`, solange sie nicht User-Agent UND
   `navigator.webdriver` überschreibt (so am 2026-09-23 abgenommen). Beides per
   `--init-script` (`Object.defineProperty(navigator, "userAgent", …)`); das Flag
   `--user-agent` greift nur beim Start des Browsers und stand am 2026-09-24 im
   laufenden Tab noch auf `HeadlessChrome`. Vor dem Klicken `navigator.userAgent`
   per `eval` VOLL ausgeben: der Abwurf ist still, kein Log, keine Anfrage.
5. **Suchbegriffe gehen mit Pseudonym zu PostHog** (bewusste Entscheidung
   2026-09-23): über die URL im Autocapture und als Ereignis `suchbegriff` aus
   dem Protokoll. Im Journal bleibt Regel 5 („nie Freitext in `detail`") bestehen.
6. **Name und Adresse des Angemeldeten tragen die Klasse `PRIVAT`**
   (`ph-no-capture`), sonst stünden sie im Replay neben dem Pseudonym. Wer eine
   Ansicht mit `session.email`, `session.name` oder `{email}` baut, setzt sie;
   `lib/analytics/replay-privat.test.ts` findet vergessene Stellen.
7. **Der Admin-Bereich bleibt ganz draußen** (`/feedback`, `/statistik`, `/login`):
   dort stehen Namen, Adressen, Freitext und Suchbegriffe ANDERER Redakteure. Das
   Skript startet dort nicht (`istAdminPfad`), und wer aus der App hineinnavigiert,
   dessen Ereignisse und Aufzeichnung verwirft `before_send`. Zweite Schicht: die
   Aufzeichnungs-Sperrliste im PostHog-Projekt (Regex auf dieselben Pfade).

## Ladezeiten echter Nutzer (seit 2026-09-24)

Die Laborwerte des Skills `kaltstart-messen` sind Einzelmessungen auf kalter
Instanz. Ob eine Änderung bei der Redaktion ankommt, zeigt p75/p90 der echten
Aufrufe je Weg und je Deploy. Dafür schickt `lib/analytics/ladezeit.ts` ein
Ereignis **`ladezeit`** mit `art` und `dauer_ms`; die Regeln (Vorlage, Klick,
kalt/warm, frisch/Cache) stehen getestet in `lib/analytics/ladezeit-regeln.ts`.
Dazu schickt posthog-js die Web Vitals (LCP, INP, CLS, FCP) als `$web_vitals`,
lokal eingeschaltet in `initOptionen` (sonst entschiede der Projekt-Schalter).

| `art` | `dauer_ms` | Aufschlüsseln nach |
|---|---|---|
| `dokument` | TTFB des vollen Seitenaufrufs, dazu `dom_bereit_ms`, `geladen_ms` | `route`, `cache` (`frisch`/`cache`/`unbekannt`), `sichtbar` |
| `seitenwechsel` | Klick auf einen App-Link bis die neue Seite steht, dazu `rsc_ms` | `ziel`, `quelle` |
| `suche` / `suche_wecken` | Anfrage an `/search` bzw. `/warmup`, auch gescheiterte | `lage` (`kalt`/`warm`/`unbekannt`), `ergebnis`; beim Wecken `weg` (`vorladen` = erster Weckruf beim HTML-Parsen, `explorer` = beim Mount) |
| `explorer_liste` | Mount bis erste Trefferliste, bei Direktaufruf `ab_start_ms` | `cache` (`sofort`/`vorgeladen`/`netz`) |
| `pdf_erste_seite` | Aufklappen bis erstes Canvas, dazu die Etappen `pdfjs_ms`, `dokument_ms`, `seiten_ms`, `render_ms` (`pdfEtappen`) | `weg` (`inline`/`seite`), `worker` (`neu`/`warm`), `pdf_kb`, `geladen_prozent` |
| `anlagen` | Klick bis Anlagen/Beratungsfolge in Heute | `ergebnis` |
| `gebiet_modal` / `gebiet_vorladen` | Wartezeit beim Öffnen (nur wenn das Vorladen nicht fertig war) / das Vorladen selbst | – |

Auswertung: PostHog-Dashboard „Ratsmonitor: Ladezeiten (echte Nutzer)"
(im PostHog-Projekt): p75/p90 je Weg,
Vorher/Nachher je Deploy, Such-Dienst kalt/warm, LCP/INP je Seite.

Jedes Ereignis trägt `route` (Seiten-Vorlage, `routeVon`), `deploy` (Commit,
7 Zeichen) und, wo der Browser ihn kennt, `netz`. `route` und `deploy` sind
zugleich Super-Properties, damit auch `$web_vitals` und Autocapture sie tragen;
`deploy` dort erst seit 2026-10-01, davor geht Vorher/Nachher bei den Web
Vitals nur nach Datum.

Was der Code nicht von selbst erzählt:

- **Nur PostHog, nicht das Journal.** Ladezeiten sind Betriebsdaten: im Journal
  stünden sie auf `/statistik` als unbekanntes Ereignis, und
  `analytics_posthog.py` schickte sie nachts ein zweites Mal zu PostHog.
- **`art: "suche"` zählt keine Suchen.** Sie feuert je Anfrage, auch bei „Mehr
  laden" und beim Weitertippen. „Hat gesucht" zählt allein der Such-Dienst. Der
  Suchbegriff geht nie mit.
- **Kalt/warm meldet der Such-Dienst** im Header `X-Such-Db-Wartezeit-Ms`
  (Wartezeit auf das Laden der DB, per `Access-Control-Expose-Headers`
  freigegeben), nicht eine Schwelle auf die Dauer: die wäre zirkulär.
- **Frisch oder Cache** liest der Browser aus `<meta name="rm-erzeugt">` im
  Wurzel-Layout: liegt die Erzeugung höchstens 20 s vor der Antwort, hat der
  Server die Seite für diesen Aufruf gerechnet. Den CDN-Status (`x-vercel-cache`)
  sieht der Browser nicht. Gilt nur für `dokument`; bei Seitenwechseln rendert
  das Layout nicht neu.
- **Hintergrund-Tabs fallen raus:** eine Messung, während der der Tab verborgen
  war, verwirft das Modul (der Browser drosselt dort): `starteMessung` für
  Start und Ende an verschiedenen Stellen, `stoppuhr`/`meldeGestoppt` für
  Start und Ende an derselben. Ausnahmen, weil netzgebunden: `dokument` (trägt
  `sichtbar: false` mit) und der Weckruf beim HTML-Parsen.
- **Der erste Weckruf an den Such-Dienst** läuft im Vorlade-Skript
  (`lib/vorladen.ts`, noch vor React) und trifft den kalten Dienst am
  häufigsten. Er hält Dauer und DB-Wartezeit in `window.__suchWecken` fest, die
  Messung meldet ihn nach dem Mount als `suche_wecken` mit `weg: "vorladen"`.
- **Vor dem Start von PostHog** puffert das Modul bis zu 50 Messungen und
  liefert sie mit ihrem eigenen Zeitpunkt nach. Startet PostHog nicht (Opt-out,
  Ausschlussliste), geht nichts raus.
- **Wo die PDF-Zeit hängt:** `dauer_ms` minus die vier Etappen ist der
  Vorlauf, bis der Viewer startet (Seite bzw. Chunk laden, Hydration). `geladen_prozent`
  ist der Anteil der Datei, der beim ersten Render schon im Worker lag: bei
  100 wartete die erste Seite auf den ganzen Download, und `dokument_ms`
  wächst mit `pdf_kb`. Ob Range-Requests liefen, sagt der Wert nicht: pdf.js
  streamt die Datei auch mit Range-Support vollständig weiter. `seiten_ms` ist die Schleife über alle Seiten für die
  Platzhalter und wächst mit `seiten`.
- **Abnahme:** wie Punkt 4 oben (User-Agent und `navigator.webdriver`
  überschreiben), Seite mit `?posthog-test&__posthog_debug=true` öffnen (ohne
  `posthog-test` startet PostHog für das Test-Konto nicht): die Konsole zeigt
  jedes `capture` samt Eigenschaften.

## Restrisiko

Nutzungsdaten von Beschäftigten sind nach §87 BetrVG mitbestimmungsrelevant.
Wer das Werkzeug in einem Haus mit Betriebsrat einsetzt, klärt die
Nutzungs-Analyse vorher mit ihm; ohne Klärung ist der wahrscheinliche Ausgang
einer späteren Beanstandung eine Löschung der bis dahin gesammelten Bestandsdaten. Genau dafür ist die gewählte
Bauweise die verteidigbare Position: gespeichert wird durchgehend pseudonym, die
Auflösung existiert ausschliesslich als lokales CLI mit einem Secret, das nie
eine Weboberfläche erreicht, kein Bildschirm zeigt je einen Namen neben einer
Nutzungszahl, und eine vollständige Löschung ist ein `gsutil rm -r` über drei
Prefixe plus je ein Profil-Objekt pro Person.

## Altwissen aus der abgelösten Fassung aktiv verwerfen

Wer die Vorgänger-Fassung kennt, muss diese fünf Punkte ausdrücklich vergessen:

- **Die Enum-Welt ist offen.** Unbekannte Event-Namen werden angenommen und
  gezählt; `lib/analytics/registry.ts` vergibt nur noch Labels und ist kein
  Türsteher mehr.
- **Es gibt keine anonyme Hälfte mehr.** Gezählt wird pseudonym (`HMAC` der
  Session-Adresse, serverseitig gerechnet, Zwilling `analytics_pseudonym.py`),
  auch im Protokoll — das Feld heißt dort `pseudonym` statt `email`.
- **Gelöscht sind** die zufällige Browser-Kennung `lib/besucher.ts` sowie
  `lib/analytics/store.ts`, `aggregate.ts`, `duration.ts` und `pages.ts`.
- **Unverändert gilt:** keine IPs, kein Freitext im Journal (`detail` trägt nur
  IDs und feste Wörter, der Pfad wird ohne Query erfasst).
- **Der Opt-out** (`?no-track`) bleibt mit Vercel Analytics geteilt.
