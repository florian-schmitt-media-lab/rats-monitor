# Daten, Caching und ISR

> Lesen vor Arbeit an einem GCS-Loader, am Explorer-Rendering, am Caching oder
> bevor ein neues Feld in einen der großen Indexe wandert.

### Datenquelle = Google Cloud Storage.

Die Vorlagen-Metadaten liegen als ein
einziges aggregiertes JSON unter
`https://storage.googleapis.com/example-ratsmonitor-data/data/explorer.json`
(geschrieben vom Python-Pipeline-Repo `rats-monitor`, nicht von dieser
App). Die PDFs liegen ebenfalls im (public-read) GCS-Bucket; jeder Index-Eintrag
trägt die fertige `pdf_view_url`. **Diese App liest nur, sie schreibt nichts** — mit
einer Ausnahme im Daten-Bucket: `data/summaries.json` bei der
Zusammenfassungs-Regenerierung (`SUMMARIES_GCP_SA_KEY`, s. [env-vars.md](env-vars.md));
alles Nutzerbezogene geht in den privaten Bucket.

### `lib/explorer-data.ts`

holt den Index per **schlichtem HTTPS-`fetch`** von
der öffentlichen GCS-URL (kein Cloud-SDK, keine Credentials — die JSON-Indexe
sind public-read) und cacht ihn in einem **modul-lokalen In-Memory-TTL-Cache**
(`lib/modul-cache.ts`, TTL = `EXPLORER_REVALIDATE`, Default 300s; mit
In-Flight-Dedup, Stale-while-Error und seit 2026-09-24 **stale-while-revalidate**:
nach Ablauf bekommt die Anfrage sofort den alten Stand, geladen wird im
Hintergrund). Vorher wartete die erste Anfrage nach Ablauf auf alle Dateien
(Vorlagenseite: acht, ~50 MB, ~2 s), und bei der Redaktion mit Minuten zwischen
zwei Klicks war das der Normalfall. Denselben Baustein nutzen Sitzungen,
Gremien, Zusammenfassungen, Beschluss-Status, Sitzungsvorschau, OCR,
Personen-Index, Themen-Register, Gremien-Historie und die geteilten
Explorer-Indexe (die letzten beiden je Schlüssel). Ohne ihn laden nur die drei
Prompt-/Kontext-Loader der Regenerier-Routen; `lib/perf-invarianten.test.ts`
hält fest, dass jeder neue `lib/*-data.ts` ihn nutzt. Jedes echte Laden schreibt eine Zeile
`[gcs-laden] <datei> <ms> <MB> prozess <s>` ins Vercel-Log (`lib/ladezeit.ts`).

**Der innere `fetch` ist NACKT — ohne jede Option. Das ist die Bedingung für
ISR und keine Nachlässigkeit** (seit 2026-08-11; vorher stand dort
`cache:"no-store"`). Die Regeln stehen nur in Nexts Quelle, nicht in der Doku:
- Nur ein **explizites** `cache:"no-store"` markiert die Route als dynamisch
  (`patch-fetch.js`: `if (cache === 'no-store')` → `markCurrentScopeAsDynamic`).
  Ein nacktes `fetch` tut das nicht; dort steht ausdrücklich „we don't consider
  autoNoCache to switch to dynamic for ISR".
- Das 2-MB-Limit, das früher als Begründung diente, sitzt **allein im Fetch-/
  Data-Cache** (`incremental-cache/index.js`, Bedingung `ctx.fetchCache`), nicht
  im Seiten-/ISR-Cache. Beim Build-Prerender wird es übersprungen
  (`isImplicitBuildTimeCache`); zur Laufzeit schreibt ein nacktes `fetch` gar
  nicht erst in den Data Cache (`isCacheableRevalidate === false`). Also kein
  Limit, kein `unhandledRejection`, keine Debug-Mail aus `instrumentation.ts`.

**Bewusst weiterhin kein `unstable_cache`/kein `fetch({next:{revalidate}})`:**
die würden den Body in den Data Cache schreiben wollen und liefen in genau das
2-MB-Limit. Das Caching macht der Modul-Cache; er liegt in reinem
JS-Modulspeicher, geht nie durch den Data/Incremental Cache und skaliert auf
beliebige künftige Archiv-Jahre. Er lebt pro Server-/Serverless-Instanz;
Cross-Request-Caching leistet zusätzlich die ISR-Seite
(`app/explorer/page.tsx`, `revalidate=300`). Exportiert außerdem
`bustExplorerCache()` (leert den Cache dieser Instanz sofort).

**`lib/loader-statisch.test.ts` hält das fest**, für alle sieben GCS-Loader:
Wer irgendwo wieder ein `cache:"no-store"` (oder überhaupt ein zweites
fetch-Argument) einbaut, nimmt `/explorer` still das Vorrendern. Die Seite
funktioniert weiter — sie ist nur wieder dreimal so langsam, und man merkt es
erst an der Ladezeit.

### `app/explorer/page.tsx` — leere Hülle, Bestand je Gebiet in Teilen (seit 2026-09-23)

Die Seite rendert nur `app/explorer/explorer-laden.tsx`. Der holt den Bestand des
eigenen Gebiets im Browser aus **`/api/explorer-aktuell/[gebiet]/[teil]`** (vier
`force-static`-ISR-Antworten je Gebiet, `AKTUELL_TEILE`) und rendert dann die unveränderte Client-Component
**`app/explorer/explorer-client.tsx`**, die das gesamte Filtern/Suchen/Sortieren
clientseitig macht. Zuordnung und Zusammenführung: `lib/explorer-teile.ts`,
Browser-Lader: `lib/explorer-aktuell-laden.ts`.

**Warum.** Bis dahin trug die ISR-Seite den ganzen Bestand als Props im HTML
(Vorlagen 9,7 MiB, Sitzungen 4,4, Gremien 2,7, Beschluss-Status 2,1). Vercel
weist jede vorgerenderte Antwort über **19,07 MiB** beim Deploy ab
(`FALLBACK_BODY_TOO_LARGE`, Build grün, Scheitern erst bei „Deploying outputs");
die Seite lag bei 18,52 MiB. Jetzt wiegt sie 44 KB, und ein Besuch lädt nur die
Teile seines eigenen Gebiets.

**Das Gebiet ist die Ladeeinheit** (`lib/explorer-teile.gebietsTeil`). Gebiete
schließen einander aus (`lib/regionen.ts`), und `applyRegion` war schon der erste
Schnitt im Client — alles darunter rechnet auf dem Gebiet, der Server schneidet
also verlustfrei vor. Vorlagen und Sitzungen gehen nach `gebietFuerFacette
(stadtFacet(r))`, Kommunenloses zum Standard-Gebiet; Gremien, Beschluss-Status und
OCR-Adressen nach dem Gebiet der Einträge ihres Slugs, ein Slug ohne Eintrag in
jedes Gebiet. Jede Antwort trägt `gebiet`; der Lader verwirft einen Teil eines
fremden Gebiets. Welches Gebiet geladen wird, entscheidet
`lib/region-spiegel.ladeGebiet`: nach dem Profil dessen Gebiet, vorher das auf
dem Gerät gespiegelte (`AppChrome` schreibt den Spiegel, sobald ein angemeldetes
Profil ein Gebiet nennt — nie eine Vermutung) — so wartet der Download nicht auf
`/api/auth/me` + `/api/preferences`. **Angezeigt wird erst mit feststehendem
Profil:** der Spiegel steuert nur den Download. Weicht das Profil ab, lädt der
Explorer das richtige Gebiet nach (`key={gebiet}` montiert neu); ein fremdes
Gebiet ist nie zu sehen. `explorer-client` rechnet mit `datenGebiet`, nicht
mit der Region der Schale: die meldet vor dem Profil die Vorbelegung.

Was man dem Code nicht ansieht:
1. **Zuordnung innerhalb des Gebiets per Hash des Schlüssels** (`lib/teil-hash.ts`), nie per
   Array-Scheibe: die Teile revalidieren unabhängig, eine Scheibe verschöbe
   beim Wachsen Einträge zwischen Teilen, und sie fielen still heraus.
   Vorlagen/Sitzungen/Beschluss-Status je Id, Gremien je Slug, OCR je URL.
2. **Alle oder keiner.** Scheitert ein Teil, zeigt der Explorer einen Fehler
   mit „Erneut versuchen" — nie einen still unvollständigen Bestand. Jede
   Antwort trägt `teile`; ein Client mit anderer Teilezahl verwirft sie
   (Deploy-Versatz).
3. **Die Metadaten (Schnitt, Archiv-Manifest, Beschluss-Arten) stehen in
   jedem Teil**, nicht auf der Seite — sonst lägen zwei ISR-Einträge um einen
   Stand auseinander.
4. **Modul-Cache statt Router-Cache, je Gebiet:** `aktuellLader.sofort(gebiet)` gibt beim
   Zurück-Navigieren den Stand synchron her (sonst landet die
   Scroll-Wiederherstellung auf dem Platzhalter); veraltet wird er sofort
   geliefert und im Hintergrund erneuert.
5. **Die Größenwache** (`lib/teil-antwort.ts`) meldet einen Teil ab 12 MiB,
   einmal je Instanz — beim Build und bei jeder Revalidierung. Abhilfe ist
   die Teilezahl (`AKTUELL_TEILE`, `ARCHIV_TEILE`); sie zu ändern ist sicher,
   mischt aber alle Teile neu. `lib/teil-antwort.test.ts` hält fest, dass
   beide Endpunkte statisch, geschlossen und bewacht bleiben.

Die ISR-Bedingungen gelten jetzt für die Teile-Route: kein `cookies()`, nackte
`fetch`-Loader, `revalidate` als Literal.

**Seit 2026-08-26 ist der Index zeit-geteilt.** Die Seite lädt
`data/explorer-aktuell.json` (letzte `AKTUELL_MONATE` Monate, seit 2026-09-16 sechs) statt des vollen Index; alles
Ältere holt der Client bei Bedarf über `/api/explorer-archiv/[gebiet]/[teil]` nach (vier Teile je Gebiet, gleiches Verfahren). Jeder Teil nennt `gesamt` (Archiv-Vorlagen des Gebiets) und `datei` (der ganzen Datei). Das Manifest der Pipeline zählt alle Gebiete; die Aktuell-Route schneidet es deshalb auf das Gebiet zu (`manifestImGebiet`: Anzahl und Monatsspanne der eigenen Archiv-Vorlagen), sodass Knopf „Archiv laden (N Vorlagen)", „Erfasst seit" und Monatsauswahl vom eigenen Gebiet sprechen. Ist das Archiv nicht lesbar oder leer (Datei fehlt), bleibt das Pipeline-Manifest stehen: der Knopf verschwindet nicht still, das Laden scheitert sichtbar, und der Aktuell-Teil friert nicht ein. Die
Entscheidung, WANN, liegt rein in `lib/explorer-archiv.brauchtArchiv`:
Volltextsuche, eine Untergrenze vor dem Schnitt, eine Obergrenze ohne
Untergrenze — oder der ausdrückliche Knopf in der Seitenspalte. Drei Fallen
dabei: (1) die **Archiv-Monate müssen in den Zeitraum-Selects stehen, BEVOR
das Archiv geladen ist** (`archivMonate` aus dem Manifest), sonst könnte
niemand einen auswählen und das Nachladen nie auslösen; (2) die
**Anreicherung** (Kurzzusammenfassung, verlinkte Namen, Themen-Chips) liegt in
`lib/explorer-anreicherung`, weil Seite UND Route denselben Explorer speisen —
bliebe sie in `page.tsx`, hätten Archiv-Karten weder Links noch Chips; (3) der
**Merge sitzt VOR `applyRegion`**, damit Facetten, Kopfzahlen, Monatsliste,
Volltext-Join und die progressive Liste unverändert über den gesamten
sichtbaren Bestand rechnen. Fehlt die geteilte Fassung, liefert
`deuteAktuell` `null` und die Seite nimmt den vollen Index — ein halber
Rollout leert sie nie.

**Was bleibt: die Datenmenge je Besucher, jetzt je Gebiet.** Sie wächst mit
den Kommunen des eigenen Gebiets. Der nächste Hebel wäre das persönliche Gebiet
(`applyGebiet`) als Ladeeinheit — Kommunen-Shards. Dafür müssen vorher
`allStaedte`, `aufschluesselung.membersOf` und die Zahlen der
Kommunen-Sichtbarkeit aus einem schlanken Meta-Endpunkt kommen statt aus dem
geladenen Bestand.

**Der Explorer wird beim HTML-Parsen warmgelaufen** (`lib/vorladen.ts` +
`app/components/ExplorerVorladen.tsx`). Ein Inline-Skript auf `/` und
`/explorer` startet die Abrufe des gespiegelten Gebiets (sonst des Standard-Gebiets) mit niedriger Priorität, statt bis zur
Hydration (~1,4 s) zu warten, und legt die laufenden Promises als
`window.__explorerTeile` ab; der Lader übernimmt sie (`nimmVorgeladen`, jeden
genau einmal, nur innerhalb der Frist) und holt selbst nur, was fehlt oder
gescheitert ist. **Bewusst Übergabe statt Browser-Cache:** die Frist
vorgerenderter Antworten setzt auf Vercel die Plattform (`max-age=0`), nicht
`headers()` in `next.config.ts` — der Lader lüde still alles doppelt, und eine
Browser-Frist ließe eine neu erzeugte Zusammenfassung nach einem Reload fünf
Minuten lang verschwinden. Fehler vor der Hydration warten als
`window.__vorladenFehler`, danach meldet `window.__vorladenMelde` (App-Schale)
direkt. Die frühere Fassung wärmte den RSC-Prefetch von `/explorer` vor
(nachgebauter `_rsc`-Cache-Buster, Abbruch beim Klick); die Seite trägt keine
Daten mehr. Mitgehärtet: `proxy.ts` beschriftet jede Abweisung mit
`Cache-Control: no-store`, s. [zugang-und-login.md](zugang-und-login.md).

**Die Trefferliste ist EINE, nach Art gruppierte Liste** (seit 2026-09-16,
`lib/treffer-gruppen.ts` + `app/components/TrefferGruppen.tsx`). Vorher standen
dort zwei Sektionen untereinander — „Protokolle & Sitzungsunterlagen" über
„N Vorlagen" —, und die Sortier-Auswahl wirkte nur auf die untere. Die Trennung
war nicht vermittelbar (eine Vorlage **ist** eine Sitzungsunterlage). Jetzt
gruppiert eine Regel beide Familien nach ihrer Art — Vorlagenarten zuerst in
fester Reihe, dann die Doktypen der Sitzungsunterlagen —, jede Gruppe steckt
hinter einem `<details>` und ist **standardmäßig zu**, und **eine**
Sortier-Auswahl oben wirkt auf alle Gruppen. Dieselbe Regel und dieselbe
Komponente tragen die Fundstellen im Personen-Dossier; wer eine dritte Ansicht
dazubaut, schreibt einen Adapter, keine zweite Regel.

Zwei Dinge, die daran hängen:
- **Gruppiert wird nach der Anzeige-Art** (`lib/vorlagenart.ts`): was je
  Kommune inhaltlich dasselbe ist, steht unter einer Art (Sandes
  Berichtsvorlage unter „Mitteilung / Bericht"), die Karte zeigt weiter den
  RIS-Namen. Die Vorlagenart-Pille in der Seitenspalte schneidet genauso —
  eine Gruppe, die anders schnitte als die Pille daneben, wäre eine zweite
  Regel. Ein Sammeltopf für seltene Arten fehlt mit Absicht: eine
  ungemappte Art bringt ihre eigene Gruppe mit. `null`/`""`
  („der Index führt keine Art") und `undefined` („nicht nachgesehen") sind
  dabei **zwei verschiedene Gruppen**.
- **Greift die gewählte Sortierung in einer Gruppe nicht** (Sitzungsunterlagen
  unter „Vorlagennummer"), steht sie nach Datum und **sagt das** in ihrer
  Kopfzeile, statt scheinbar sortiert dazustehen.

**Die Trefferliste rendert progressiv** (seit 2026-08-21,
`lib/karten-nachladen.ts`): `KARTEN_START = 60` Karten sofort, je
`KARTEN_SCHRITT` weitere, sobald ein unsichtbarer Anker am Listenende in die
Nähe des Sichtfelds kommt (`NachladeAnker`, `IntersectionObserver`), hart
gedeckelt bei `KARTEN_MAX = 400`. Seit der Gruppierung sitzt dieser Mechanismus
**je Gruppe** — eigener Zähler, eigener Anker, eigener Überlauf-Hinweis —, und
eine zugeklappte Gruppe rendert **gar keine** Karten (das `<details>` ist
kontrolliert; ein unkontrolliertes hätte sie im DOM und nur versteckt). Damit ist
auch die frühere Sitzungs-Sektion gedrosselt, die bis zu 400 Karten ungebremst
ins DOM legte. Vorher standen alle 400 sofort im DOM.
Gemessen auf `/explorer` ohne Filter: **2.679 statt 14.720 DOM-Knoten** und
182 statt 1.516 Links in der Liste. Vier Punkte, die man dem Code nicht
ansieht:
1. **Gefiltert wird weiter über den ganzen Bestand.** Nur das Rendern ist
   gestückelt — Trefferzahl, Facetten-Zahlen und Sortierung sehen
   unverändert die volle Menge. Der Payload schrumpft dadurch **nicht**
   (s. Absatz davor); das ist der nächste, größere Schritt.
2. **`karten` gehört in die Abhängigkeiten des Observer-Effekts.** Ein
   `IntersectionObserver` meldet nur WECHSEL: bliebe der Anker nach dem
   Nachlegen im Sichtfeld, käme nie wieder ein Ereignis und die Liste hinge.
   Ein neuer Observer je Schwung meldet dagegen sofort den aktuellen Stand.
3. **Der Überlauf-Hinweis („… und X weitere") erscheint ERST an der
   Obergrenze.** Stünde er schon nach dem ersten Schwung, läse er sich wie
   „mehr gibt es nicht", obwohl direkt darunter weitere Karten nachkommen.
4. **Jeder Filterwechsel setzt auf den ersten Schwung zurück** (`filtered`
   ist die Abhängigkeit). Wer dabei ganz unten steht, lädt sich über den
   Anker sofort wieder bis zur Obergrenze hoch — das ist der alte Zustand,
   also nie schlechter als vorher, und es korrigiert sich beim nächsten
   Filterwechsel weiter oben.

**Zeitangaben dürfen im ISR-Cache nicht einfrieren.** Das „Stand"-Datum im
Explorer-Kopf rechnet seit 2026-09-23 der Browser (`explorer-laden.tsx`, mit
`datumInBerlin(new Date())` aus `lib/format-date.ts`), weil der Explorer nicht
mehr vorgerendert wird. Auf den übrigen ISR-Seiten gilt weiter: der Server
liefert nur den Startwert, der Client zieht nach dem Mount nach. **Jede
weitere „jetzt"-Angabe auf einer ISR-Seite braucht dieselbe Behandlung.**

### Teilbarer Filterzustand (URL-Sync).

Der komplette Filterzustand (Suche,
Stadt, Vorlagenart, Dienststelle, Gremium, Zeitraum, Sortierung) spiegelt sich
in der URL-Query, damit ein gefilterter Stand per Link teilbar ist. Serialisierung
liegt rein/testbar in **`lib/url-state.ts`** (`encodeFilters`/`parseFilters`,
kurze Param-Namen `q/stadt/art/dst/gremium/von/bis/sort`, Defaults werden
weggelassen). Gelesen wird **erst nach dem Mount** (SSR rendert Defaults → keine
Hydration-Mismatch), geschrieben per `window.history.replaceState` (kein History-
Spam, kein Reload; Next.js 16 unterstützt die native History API). Bewusst **ohne**
`useSearchParams` — das würde die ISR-Seite hinter eine Suspense-Boundary in den
Client-Render zwingen. Reine Anzeige-Prefs (Dropdown-Sortierung, localStorage)
und das transiente Gremium-Popover werden **nicht** synchronisiert. Ein per Link
wiederhergestellter Dienststelle-/Gremium-Filter bleibt erhalten, auch wenn dessen
Vorlagen aus dem rollierenden Zeitfenster gefallen sind (`keepGremiumFilter` in
`lib/filter-sort.ts`); nur eine zur Stadt-Auswahl unpassende Kommune wird verworfen.

### `app/api/revalidate/route.ts`

On-Demand-Cache-Bust via
`?secret=<REVALIDATE_SECRET>` (leert die Modul-Caches dieser Instanz, auch den
der zeit-geteilten Ableitungen, und revalidiert alle Explorer-Teile, aktuell wie
Archiv). Optional als Webhook
aus dem stündlichen Cloud Run Job, damit neue Vorlagen sofort statt erst nach
Ablauf des ISR-/TTL-Fensters erscheinen.

**Die Route liegt seit dem Login-Zwang (2026-08-11) HINTER dem Proxy** — sie
steht nicht in `OFFEN`. Ein Aufruf ohne `rm_user`-Cookie bekommt die 401 des
Proxys (`{"error":"Unauthorized"}`), noch bevor der eigene Secret-Check greift
(der antwortet mit kleinem `unauthorized`). An den Fehler-Bodies sind die
beiden auseinanderzuhalten. Heute tut das niemandem weh: **kein** Cloud-Run-Job
ruft den Webhook, keine Python-Datei kennt `REVALIDATE_SECRET` (geprüft
2026-08-13). Wer ihn verdrahtet, muss die Route aber erst in den
Proxy-Ausnahmen eintragen — sonst schlägt der Webhook still mit 401 fehl, und
die einzige Folge ist, dass neue Vorlagen wie gehabt erst nach dem TTL
erscheinen. Also ein Fehler, den man nicht bemerkt.


### `lib/sitzungs-summaries-data.ts` (seit 2026-09-16)
Die **Sitzungsvorschau aus der Einladung** (`data/sitzungs-summaries.json`, geschrieben von `build_sitzungs_summaries.py`). Muster 1:1 von `summaries-data.ts`: nackter `fetch`, modul-lokaler TTL-Cache mit In-Flight-Dedup, Ausfall wird per `reportServerError` gemeldet und degradiert auf `{}`.

Zwei Dinge, die man dem Loader nicht ansieht:
- **Eigenes Artefakt, nicht `summaries.json`.** Dort ist der Schlüssel die Vorlage-Id, hier die Sitzungs-Id, und `summaries.json` hat zwei Schreiber. Ein gemischter Namensraum veränderte die Bedeutung eines gelesenen Bestands für jeden Leser, der es nicht weiß.
- **Einträge ohne `text` werden verworfen.** Die Pipeline speichert `{uebersprungen: "zu_kurz"}`, wenn die Einladung nur ein Anschreiben ohne Tagesordnung ist — der Marker verhindert dort einen stündlich wiederholten Modellaufruf, hier soll er keine leere Kachel rendern.

Server-Join auf der Sitzungsseite (`app/sitzung/[slug]/[sourceId]/page.tsx`): nur der eine Text geht an den Client, nie die Map — Muster `beschluss-status.json`.

## Bezug zum Pipeline-Repo

Der Index wird im Repo `rats-monitor` erzeugt/gepflegt:
- `build_s3_index.py` — einmaliger Backfill aus der lokalen SQLite-DB.
- `s3index.py` + `scrape_incremental.py` — der stündliche Cloud-Run-Lauf merged neue
  Vorlagen idempotent (per `id`) in `data/explorer.json`.
  Schema je Eintrag: `id, slug, stadt, kommune, vorlagennummer, betreff, dienststelle,
  vorlagenart, freigabedatum, detail_url, pdf_view_url, dokumente[], beratungen[]`.
  `dokumente[]` = Vorlage + Anlagen (`rolle/label/url/reihenfolge`, URL bereits als
  öffentliche GCS-URL), `beratungen[]` = Beratungsfolge (`gremium/sitzungsdatum/status/
  beschluss/oeffentlich`), `kommune` = Mitgliedskommune (Samtgemeinde-Split, Fallback
  Portal-Stadt).

**Gremien-Stammdaten (Feature D):** Eine zweite GCS-Datei `data/gremien.json`
(dict `slug -> Gremium[]`, geschrieben von `s3gremien.py` im Pipeline-Repo) wird
über `lib/gremien-data.ts` (gleiches modul-lokales TTL-Cache-Muster wie
`explorer-data.ts`, s. oben — präventiv am 2-MB-Data-Cache-Limit vorbei, falls die
Datei wächst) geladen. `lib/gremien.ts` enthält die reinen, mit Vitest getesteten Helfer
(`normalizeGremiumName`, `buildGremiumLookup`, `matchGremium`, `fraktionEntries`,
`groupMitgliederByFraktion`, `beratungenIncludeGremium`). Damit: (1) klickbare
Gremien in der Beratungsfolge → Profil-Popover (`GremiumPopover`, mit Scroll-Lock),
(2) kanonischer Gremien-Filter + Steckbrief (`GremiumSteckbrief`). Fehlt die Datei,
fällt der Explorer still auf die reine Vorlagen-Ansicht zurück.

**Sitzungsdokumente (Filtergruppe):** Eine dritte GCS-Datei `data/sitzungen.json`
(ein Eintrag pro Sitzung samt Dokumenten `doktyp/label/status/freigabedatum/url`,
geschrieben von `s3sitzungen.py` im Pipeline-Repo) wird über
`lib/sitzungen-data.ts` (TTL-Cache-Muster wie `explorer-data.ts`, da die Datei mit
dem Archiv wächst; `bustSitzungenCache()` hängt am `/api/revalidate`-Webhook)
geladen. `lib/sitzungen.ts` enthält die reinen, mit Vitest getesteten Helfer
(`doktypBucket`, `DOKTYP_BUCKETS`/`DOKTYP_LABEL`, `flattenSitzungsDokumente` —
ein Record **pro Dokument**, nicht pro Sitzung — und `sitzungsDokToHit` als
Adapter auf den `Hit`-Typ der `SitzungCard`). Damit: Sidebar-Filtergruppe
„Sitzungsdokumente" (Pillen je Doktyp, URL-Param `sdok`) und ein **Browse-Modus**
der Sitzungs-Gruppen — ohne Suchbegriff zeigt eine aktive Doktyp-Pille alle
passenden Sitzungsdokumente (Stadt/Gemeinde/Gremium/Zeitraum greifen), mit
Suchbegriff filtern die Pillen die FTS-Sitzungs-Treffer. Fehlt die Datei,
verschwindet die Filtergruppe still.

**`POST /api/vorlagen-meta`** liefert Vorlagenart und Freigabedatum zu einer
Liste von PDF-URLs. Hintergrund: Ein Treffer des Such-Service trägt für Vorlagen
weder Art noch Datum — die FTS-Tabelle hat diese Spalten schlicht nicht. Der
Explorer braucht die Route nicht (er hat den Index ohnehin im Speicher und joint
dort), das **Personen-Dossier** schon: dort bleibt der Index bewusst auf dem
Server. Der Join läuft über die **PDF-URL**, nicht über
`vorlageKey(slug, vorlagennummer)` — `build_fulltext_db._iter_docs` baut die
FTS-Zeilen aus exakt den URLs aus `explorer.json`, die URL ist also byte-gleich
auf beiden Seiten und je Dokument eindeutig. Über `vorlageKey` fielen dagegen
alle Vorlagen eines Portals ohne Vorlagennummern zusammen.
Bei Mehrdeutigkeit (dieselbe URL an zwei Vorlagen mit abweichender Angabe)
antwortet die Route gar nicht für diesen Schlüssel. Reine Logik +
Body-Validierung in `lib/vorlagen-meta.ts` (`MAX_URLS = 200`), Muster
`personen-stamm`.

**`GET /api/vorlage-extra?id=<vorlagen-id>`** (seit 2026-09-24) liefert
Anlagen und Beratungsfolge EINER Vorlage für den Anlagen-Knopf der
Heute-Ansicht: Dokumente, Beratungen, nur die Gremien der Beratungsfolge
(nicht die des Portals), Sitzungs- und Kalendertermine, Protokoll-Beleg. Der
Heute-Feed trägt davon nur die Anzahl, weil er an jeden Besucher der
Startseite geht; die Liste kommt erst beim Aufklappen. Dynamisch, liest aus
denselben Modul-Caches wie `/vorlage/…`. Reine Logik in `lib/vorlage-extra.ts`.

**Themen (Entitäten-Register):** Drei optionale GCS-Dateien — `data/entities-index.json`
(kompakte Liste), `data/entities/<id>.json` (Detail, on-demand) und
`data/entities-bydoc.json` (Map GCS-PDF-Key → Entitäten des Dokuments), geschrieben
von `build_entities.py` im Pipeline-Repo — werden über `lib/entities-data.ts`
(TTL-Cache-Muster wie personen-data.ts, `ENTITIES_LOCAL_DIR` für Dev) geladen.
`lib/entities.ts` enthält die reinen, mit Vitest getesteten Helfer (`TYP_LABELS`,
`isValidEntityId`, Facetten-Zählung, `filterEntities`, `chipsForDoc`,
`buildEntityChipsMap`, `pdfKeyFromUrl`, Themen-URL-State). Damit: (1) **`/themen`**
Übersicht mit Typ-/Stadt-Facetten + Suche (URL-Sync wie der Explorer),
(2) **`/themen/[id]`** Detailseite mit chronologischer Dokumentliste (PDF-Links mit
`&entity=<id>`), (3) **Themen-Chips** auf den Explorer-Karten (max 3, `fraktion`
nie, server-seitig abgeleitet in `app/explorer/page.tsx`), (4) **klickbare Entity-Highlights**
im PDF-Viewer (`findEntityHighlights` in `lib/pdf-highlight.ts`, eigene blaue Farbe,
Klick → Themen-Popover mit Link auf `/themen/<id>` bzw. Personenprofil). Fehlen die
Dateien (Register noch nie gebaut), degradiert alles still: keine Chips, keine
Highlights, `/themen` zeigt einen leeren Zustand mit Hinweis.
