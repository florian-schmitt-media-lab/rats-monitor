# Seiten, Navigation und Verlinkung

> Lesen vor Arbeit an einer Seite, der Kopfleiste, einer Karte oder einem Link
> zwischen zwei Ansichten.

### Vier Bereiche, eine Kopfleiste (seit 2026-08-07).

Die App ist
gegliedert in **Heute** (`/`),
**Explorer** (`/explorer`), **Abos** (`/abos`, bis 2026-10-07 „Meine Themen"
unter `/themen-monitoring`), **Mandatsträger** (`/personen`).

Seit 2026-10-07 bündelt **Abos** alle Abo-Arten unter drei Kacheln, die
zugleich Reiter sind (Gremien & Sitzungen, Themen, Mandatsträger). Die Leiste
bleibt so bei vier Bereichen. `/themen-monitoring` leitet auf
`/abos?art=themen` um (`next.config.ts`); Anlegen und Bearbeiten eines Themas
bleiben unter `/themen-monitoring/neu` und `/themen-monitoring/<id>/bearbeiten`
und zählen per `NEBENPFADE` zum Reiter „Abos".

Seit 2026-09-29 ist die Leiste eine „Ruhige Leiste" (Rückmeldung: die Einträge standen so
dicht, dass man nicht sah, was es gibt). Die Marke ist nur „Ratsmonitor",
ohne Verlagszeichen. Der ausgegraute Platzhalter „Frag den Ratsmonitor" ist raus,
bis die Funktion gebaut ist. Die Werkzeuge rechts tragen ihr Wort, „Abmelden"
liegt im Kontomenü hinter Avatar und Name (`KontoMenue.tsx`). Die Stufen, in
denen die Leiste bei wenig Breite Wörter abgibt, stehen im Kommentar über den
`@container kopf`-Regeln in `globals.css`.

### `app/components/AppChrome.tsx`

ist die Schale: sie hält den
Anmeldezustand (EIN `/api/auth/me` für die ganze App), die ausgeblendeten
Kommunen (`/api/preferences`) und das Feedback-Modal und stellt beides über
einen Context bereit (`useAppChrome`). Vorher steckte all das mitten in
`explorer-client.tsx` und existierte auf den Unterseiten gar nicht.

### `app/components/AppHeader.tsx`

ist nur die Darstellung; Bereichsliste
und Aktiv-Erkennung liegen rein/testbar in **`lib/navigation.ts`**
(`NAV_BEREICHE`, `istAktiv`, `zeigtKopfleiste`). `zeigtKopfleiste` ist eine
**Ausschluss**liste (`/pdf`, `/login`, `/feedback`, `/statistik`) — eine
neue Seite bekommt die Navigation damit von selbst, statt still aus der App
herauszufallen.

### Die Kopfleiste klebt

(`position:sticky`, seit 2026-08-11): Bereichs-
wechsel und Feedback sollen ohne Hochscrollen erreichbar sein. Ihre Höhe ist
deshalb FEST und liegt als CSS-Variable `--kopf-hoehe` auf `:root`; **jede**
weitere sticky-Ebene (Explorer-Filterspalte, Knopfleiste der aufgeklappten Karte,
Personen-Spalte, Gebiets-Spalte) und das `scroll-margin-top` der Karten
rechnen ihren Abstand darauf auf. Wer die Leiste umbaut, ändert nur die
Variable. Der Explorer-Kopf selbst ist weiter nicht sticky. Kein
Prompt-/Analyse-Dock am unteren Rand.

### Die Knopfleiste mit offenem PDF (seit 2026-09-24)

Explorer-Karte, `/vorlage/…` und die Einträge der Heute-Ansicht teilen EINE
Knopfleiste: `app/components/DokumentLeiste.tsx` (Hook `useDokumentLeiste` +
Komponente), der aufgeklappte Anlagen-Block (nur noch Heute) ist `VorlageExtra.tsx`. Die Leiste
muss direktes Kind des Elements mit `leiste.klassen` sein (`.is-expanded > .card-leiste`), den
Innenabstand der Karte liest sie aus `--karte-pl`/`--karte-pr`. Heute lädt
Anlagen und Beratungsfolge beim ersten Aufklappen über `/api/vorlage-extra`
nach (`FeedEintragKarte.tsx`); Sitzungsdokumente bekommen statt des
Anlagen-Knopfs „Zur Sitzung".

Klappt ein PDF auf, klebt nur die
Knopfleiste (`.card-leiste`), nicht mehr der ganze Kartenkopf: der belegte samt
Kurzzusammenfassung rund ein Drittel der Höhe über dem PDF. Sobald die Leiste
wirklich klebt, zeigt sie deckungsgleich eine Kompaktzeile (PDF zu, Nummer,
Titel, Kurzfassung als Popover, Anlagen/Beratungsfolge, neuer Tab). Die
Leistenhöhe ändert sich dabei nie, sonst pendelt die Scroll-Verankerung.
„Klebt" misst Kopf-Unterkante gegen Leisten-Oberkante
(`lib/karten-leiste.ts`); der Kopf ist deshalb `flow-root` und die Leiste hat
oben und unten nur Padding, nie Margin. Beim Öffnen des PDFs klappt eine offene
Beratungsfolge zu, sonst dockte sie wieder in die Leiste (gilt nur noch für Heute).

### Beratungsfolge rechts in der Vorlagen-Karte (seit 2026-10-14)

In Explorer und auf `/vorlage/…` stehen Beratungsfolge und Anlagen dauerhaft als
rechte Spalte der Karte (`app/components/BeratungsSpalte.tsx`); der Knopf „N Anlagen ·
Beratungsfolge" entfällt dort, hinter dem Leisten-Knopf bleibt nur der
Protokoll-Beleg der Detailseite. Heute behält den Aufklapper (`VorlageExtra`).
Welche Station erledigt, nächster Termin, offen oder nach einem Rückzug still
ist, wo Kalender und Abo stehen und wie lange Ketten gekappt werden, entscheidet
`lib/beratungs-spalte.ts` mit dem „heute" des Browsers. Das Abo-Angebot steht an
genau einer Station: „Sitzung abonnieren", wo die künftige Sitzung bekannt ist
(Kalendertermin aus `buildSitzungenIndex`), sonst „Gremium abonnieren"; nur bei
eindeutigem Gremium, nie nach „zurückgezogen" (`GremienAboKnopf` mit
`variante="kompakt"`). Die klebende Leiste ist jetzt Kind der linken Spalte
(`.karte-links` trägt `leiste.klassen`), der Sprung an den Kartenanfang sucht
`.card`/`.hit`. Unter 760 px Kartenbreite (Container Query `karte`) wird die
Spalte zu einer Zeile, die die Kette aufklappt; eine einzelne Station ohne
Anlage steht dort ganz da. Die Detailseite ist dafür 1240 px breit.

### Menü „Ansicht“: Textgröße und Farbschema (seit 2026-09-23)

`app/components/AnsichtMenue.tsx` in der Kopfleiste, der Zustand in AppChrome
(`ansicht`, `setzeAnsicht`). Die Textgröße ist der Seiten-Zoom: eine Stufe
setzt `data-textgroesse` auf `<html>`, die Faktoren (1 / 1,1 / 1,25 / 1,45)
stehen allein in `globals.css`. Beide Achsen liegen dreifach vor, mit
`lib/darstellung.ts` als einziger Stelle für Regeln: im Konto (`theme`,
`textgroesse`, `null` = nie gewählt), als localStorage-Spiegel, den das
Head-Script `kopfScript()` vor dem ersten Paint anwendet, und als Attribut.
Wer gewinnt, wenn Konto und Gerät auseinanderliegen, entscheidet
`gleicheDarstellungAb`. Ohne Konto-Antwort bleibt der Gerätewert.
AppChrome speichert je Feldgruppe (Gebiet ODER Ansicht), und die Route ändert
nur mitgeschickte Felder (`mergePreferences`). So schreibt eine Textgrößen-Wahl
nie einen veralteten Gebietsstand zurück. Ein noch offener Sammel-PUT geht beim
`pagehide` per `keepalive` raus, sonst ginge eine Wahl mit sofortigem Neuladen
verloren.

Folgen des Zooms für jede Arbeit am CSS: Media-Queries sehen die ungezoomte
Fensterbreite, Container-Queries die Layoutbreite. Die Kopfleiste schrumpft
deshalb über `@container kopf`. Die Seitenraster (`.heute-grid`, `.mand-grid`,
`.layout` …) hängen noch an `@media` und werden bei „Sehr groß“ auf kleinen
Fenstern eng, bleiben aber benutzbar. Zieht man sie nach, dann nach demselben
Muster. `vh` wächst mit dem Zoom, eine Höhe aus `vh` wird durch `var(--zoom)`
geteilt (`@supports (zoom:1)`-Blöcke). JS, das Fensterpixel in Layoutpixel
umrechnet, teilt durch `aktuellerZoom()` (Scroll-Lock in `Popover.tsx`).

### Der Explorer lag bis dahin auf `/`.

Sein Filterzustand steckt in der
Query und ist faktisch öffentliche Schnittstelle (geteilte Links in
Feedback-Mails und Lesezeichen der Redaktion). `lib/explorer-link.ts`
(`altenExplorerLinkUmleiten`, abgeleitet aus `FILTER_PARAMS` in
`lib/url-state.ts` — bewusst keine zweite Liste) leitet einen Aufruf von
`/` MIT Filter-Query samt Query auf `/explorer` um. **Wer einen neuen
Filter-Parameter einführt, ergänzt ihn in `url-state.ts`; die Umleitung
zieht dann automatisch nach.**

### `app/page.tsx` ist die Heute-Ansicht

, nicht mehr der Explorer. Sie baut
ausschließlich auf vorhandenen Quellen auf und legt keine neuen Daten an:
Feed aus `explorer.json` + `sitzungen.json` (serverseitig verdichtet, s.u.),
Gebiet aus derselben `hiddenStaedte`-Einstellung wie das Auge im Explorer,
Themen aus dem vorhandenen Abo-Dienst — zugeordnet über die **Dokument-Id**
(`lib/abo.trefferDokumentId`), nicht über den Titel: Der Abo-Dienst reicht die
Id aus `explorer.json`/`sitzungen.json` unverändert durch, und zwei Kommunen
können denselben Betreff führen („Bebauungsplan Nr. 12"). Deshalb trägt jeder
Feed-Eintrag neben `id` (Schlüssel des Gelesen-Zustands) eine `quellId` — bei
Sitzungsdokumenten sind die beiden NICHT identisch, dort ist `id` die
Dokument-URL, die der Abo-Dienst gar nicht kennt. Reine Logik in **`lib/heute.ts`**
(`begruessung`, `baueFeed`, `gebiet`, `anstehendeSitzungen`, `stundeInBerlin`)
und **`lib/besuch.ts`** (letzter Besuch, Gelesen-Zustand, `besuchSatzTeile`,
`feedAuswahl`). Fünf Punkte, die nicht aus dem Code folgen:
1. **Der Feed wird auf dem SERVER gebaut und gekappt** (`FEED_ROHMENGE`).
   `explorer.json` ist ~6 MB und wächst mit jedem Archiv-Jahr — er darf nicht
   in den Browser. Deshalb trägt jeder Feed-Eintrag seinen `stadtFacet`-Wert
   mit: nur so lässt sich das persönliche Gebiet im Browser anwenden, ohne den
   ganzen Index zu verschicken.
2. **Sitzungsdokumente sortieren nach Freigabe-, nicht nach Sitzungsdatum.**
   Niederschriften erscheinen regelmäßig Wochen nach der Sitzung (gemessen:
   54 Tage). Nach Sitzungsdatum sortiert stünde ein frisches Protokoll ganz
   unten — unsichtbar genau dann, wenn es neu ist. Dafür trägt
   `SitzungsDokFlat` das `freigabedatum` des Dokuments; wo es fehlt (ALLRIS
   classic, regisafe kennen es nicht), bleibt das Sitzungsdatum der Rückfall.
3. **Neu heißt „noch nie auf Heute gestanden", nicht ein Datum** (seit
   2026-09-29, `lib/besuch.neuSeitBesuch`). Der Browser merkt sich je Gebiet
   die Ids, die schon angezeigt wurden (`GESEHEN_KEY`, localStorage, je Gerät
   wie das Häkchen). Angezeigt heißt gesehen: beim nächsten Besuch ist es weg,
   wer etwas behalten will, markiert es als ungelesen. Die frühere Datumsregel
   (Freigabedatum ab dem Besuchstag, `istUngelesen`) scheiterte an drei Stellen:
   ein heute eingetroffenes Protokoll mit altem Sitzungsdatum fiel durch,
   Zukunftsdaten mancher Portale hielten Dokumente für immer fest, und ein
   zweiter Besuch am selben Tag zeigte alles noch einmal. Sie gilt nur noch
   einmalig für ein Gebiet ohne gemerkten Stand (Browser von vor der
   Umstellung). `gesehenNachBesuch` merkt nur, was angezeigt wurde: der
   Überlauf über `FEED_SICHTBAR` rückt beim nächsten Besuch nach, Neues aus
   abgewählten Kommunen erscheint, sobald das Gebiet sie wieder einschließt.
   Einzige Ausnahme ist der Altbestand, solange für das Gebiet nichts gemerkt
   ist: beim allerersten Besuch (dann stehen die neuesten Dokumente da) wird
   der ganze Feed Ausgangsstand, beim Übergang alles, was nach der alten
   Regel schon gelesen war.
4. **Maßgeblich ist der Stand zu Beginn des BESUCHS** (`standFuerAufruf`,
   `AUFRUF_KEY`). Ein Besuch dauert zwei Stunden ab dem ersten Aufruf; jeder
   weitere Aufruf darin (Titel öffnen und mit „Zurück" wiederkommen, Neuladen,
   zweiter Tab) misst am selben Stand. Sonst wäre nach „Zurück" alles eben
   Angezeigte schon gesehen und der Feed leer. Was man während des Besuchs
   abhakt, bleibt ausgegraut an seinem Platz und fällt erst beim nächsten
   Besuch weg, sonst spränge die Liste unter dem Mauszeiger. Mehr Neues als
   `FEED_SICHTBAR` sagt die Seite unter dem Feed an; „Alle als gelesen" hakt
   nur das Sichtbare ab.
5. **Jede Zahl im Besuchssatz ist ein Knopf auf genau die Einträge, die sie
   zählt** (seit 2026-09-29, `besuchSatzTeile` → `feedAuswahl`; PostHog zeigte
   Klicks auf den Text). „N Dokumente" zeigt alle neuen ungekappt, „X davon zu
   deinen Themen" nur die Themen-Treffer, mit sichtbarem Rückweg; eine Null
   bleibt Text, und ebenso jede Zahl, deren Auswahl die sichtbare Liste nicht
   ändert (`auswahlWirkt`: 3 neue bei 40 sichtbaren wären ein toter Klick).
   Die drei Einstiegskacheln (Explorer, Thema anlegen, Mandatsträger) stehen
   seit 2026-09-29 bei jedem Besuch, als dauerhafter Anstoß. Der Erstbesuch nennt statt eines Versprechens die letzten
   7 Tage im Gebiet (`neuInLetztenTagen`, am ungefilterten Gebiets-Feed).
   Reicht der serverseitig gekappte Feed nicht über die Woche zurück, gibt es
   `null`, und der Satz schweigt über die Zahl; bei leerem Gebiet fällt der
   Zahlteil ganz weg (`gebietLeer`). Nach dem Klick scrollt
   `lib/scroll-unter-kopf.ts` nur, wenn der Anfang von Band bzw. Feed nicht
   schon im Bild steht, und dann unter die klebende Kopfleiste
   (`scrollIntoView` legte das Band darunter).

### Die Seitenspalte auf Heute lässt sich anpassen (seit 2026-10-07)

Reihenfolge und Ausblenden der drei Kästen, gespeichert im Konto (Profilfeld
`heuteSpalte`, `lib/preferences.ts`) wie Textgröße und Farbschema. Regeln in
`lib/heute-spalte.ts`, Bedienung in `app/components/heute-spalte/Seitenspalte.tsx`. Was nicht aus dem Code folgt:

1. **`reihenfolge` führt auch die ausgeblendeten Kästen.** Daran hängt
   „Einblenden an den alten Platz"; `verschiebe` tauscht nur unter den
   sichtbaren. Einen neuen Kasten setzt `normalisiereSpalte` sichtbar an seinen
   Standardplatz, auch bei schon angepassten Profilen. Der Server prüft die
   Kasten-Ids nicht, sonst löschte ein Rollback still die Wahl einer neueren
   Fassung.
2. **Flacker-Schutz über eine Brücke, nicht über CSS-`order` auf Dauer.** Die
   Seite ist ISR und kennt das Konto nicht. Das Head-Script
   (`heuteSpalteScript`, `app/layout.tsx`) setzt aus dem Gerätespiegel
   CSS-Variablen auf `<html>`, die Kästen lesen sie per Inline-Stil, bis
   AppChrome `heuteSpalteBereit` meldet. Dann rendert React die echte
   DOM-Reihenfolge und nimmt die Variablen im selben Layout-Effekt weg; so
   stimmt die Tab-Reihenfolge, sobald die Seite bedienbar ist. Weicht das Konto
   vom Spiegel ab (anderes Gerät), springt die Spalte nach dem Profil einmal.
3. **Konto gegen Gerät** wie bei der Ansicht (`gleicheSpalteAb`): eine
   Änderung in dieser Sitzung bleibt, sonst gewinnt das Konto, ein leeres Konto
   übernimmt den Gerätestand. „Standard wiederherstellen" schreibt den Standard
   ausdrücklich, `null` heißt immer „nie angepasst".
4. **Profil-PUTs laufen nacheinander** (`lib/nacheinander.sammelnderVersand`
   in `AppChrome.sendeProfil`), sonst könnte „Kasten ausblenden" ein schnell
   folgendes „Rückgängig" überholen. Was noch wartet, liegt in einem
   gesammelten Stand: der `keepalive`-PUT beim Verlassen der Seite nimmt ihn
   sofort mit, sonst verschwände er beim Neuladen mit der Seite.
5. **Ein leerer Kasten bietet „Kasten ausblenden" selbst an**, gleich stark wie
   der Weg ihn zu füllen (heute nur „Beobachtete Personen"). Ein vierter Kasten
   ist ein Eintrag in `KASTEN_IDS` und in der `kaesten`-Karte von
   `heute-client.tsx`; Head-Script und CSS ziehen von allein nach.

### `/personen`: Filterleiste, Kacheln, Ergebnis, Dossier

Die Seite
rendert serverseitig nur das Dossier (`?p=<id>`); alles andere holt
`app/personen/mandatstraeger-client.tsx` als **ein Teil je Gebiet** aus
`/api/mandatstraeger/[gebiet]` (`lib/mandatstraeger.teilFuerGebiet`: Index ⨝
gremien.json ⨝ `data/raete.json` ⨝ `data/personen-journal.json`). Der
Personen-Index (3 MB, alle Gebiete) geht nicht mehr an den Browser.

- **Drei Zustände, eine Leiste.** Ohne Filter: „Zuletzt angesehen" und die
  Kacheln wie unter /abos (`.ga-*`), Tafel darunter. Mit Filter: Ergebnis-
  tabelle mit Kontakt je Zeile; ist das Gremium ein Rat, steht die
  Ratsansicht darüber. Mit `?p=`: Dossier, bei aktivem Filter mit der
  Trefferliste links.
- **Filter in der URL** (`lib/mandatstraeger-url.ts`, bewusst nicht in
  `url-state.FILTER_PARAMS`). Getippt wird per `history.replaceState`, sonst
  rendert jede Taste die dynamische Seite neu; Dossier-Links tragen den Filter
  mit, damit „Zurück" in dieselbe Liste führt.
- **Zähler wie im Explorer:** jede Rubrik unter allen übrigen Filtern
  (`lib/mandatstraeger-filter.facetten`). Kommune filtert über Top-Facetten
  (Namensraum-Falle unten).
- **Konto statt Gerät:** Kacheln (`mandSeite`), „Zuletzt angesehen"
  (`mandZuletzt`, geschrieben von `ZuletztMerken` in `PersonProfile`, also an
  allen drei Wegen ins Dossier) und eigene Ansichten (`mandAnsichten`) sind
  drei getrennte Profil-Gruppen in AppChrome: ein veralteter Tab, der ein
  Dossier öffnet, schreibt so nie eine alte Ansichten-Liste zurück.
- **Vier Kacheln stehen auch leer da** und sagen, wie man sie füllt;
  Spitzenämter ist im Standard ausgeblendet (`lib/mandatstraeger-kacheln`).
  Fehlt ein Artefakt (Journal, Räte), schweigt die Kachel statt „0" zu
  behaupten.
- **Abos nur als Glocke, Filter „beobachtet" und Knopf im Dossier;**
  verwaltet wird unter `/abos?art=personen`.

`/person/<id>` und das Intercepting-Modal aus dem Explorer bleiben unverändert.

### „Wo der Name im Volltext auftaucht"

(`app/components/PersonFundstellen.tsx`)
ist der einzige Teil des Dossiers, der zur Laufzeit sucht: eine
Client-Component fragt den Such-Service direkt aus dem Browser
(`warmupSearch` + `searchFulltext(nachname, 100)`), wie der Explorer. Drei
Punkte, die nicht aus dem Code folgen: (1) Die Suche ist eine **Präfix**suche
(„Meyer" trifft „Meyerhoff"). Das wird NICHT weggefiltert (es ist die
Suchsemantik der ganzen App), sondern benannt: „Treffer für ‚Meyer…'".
(2) **Kommunen-Filter ohne Mapping** — Personen-Index und Such-Service führen
Kommunen im GLEICHEN Namensraum als reine Namen („Bersenbrück"); das ist an
echten Daten geprüft. Nicht mit dem Gebiet verwechseln, das Facetten führt
(s. Namensraum-Falle unten). (3) Die Trennung inhaltliche Nennung ↔ reine
Anwesenheitsliste ist eine **Heuristik** (`lib/fundstellen.ts`,
`klassifiziereFund`/`teileFunde`: Schlüsselwörter, Großschreib-Dichte,
Satzbau-Indiz, im Zweifel „inhalt"). Sie liegt manchmal daneben, deshalb
steht der eingeklappte Bereich unter dem Zusatz „automatisch einsortiert,
kann danebenliegen". Bewusste Abweichung vom Mockup: **keine Seitenzahl** —
der Such-Service liefert keine.

Seit 2026-09-16 stehen die Treffer nicht mehr als flache Liste da, sondern
**nach Art gruppiert hinter Klappmenüs**, alle zunächst zu, mit **einer**
Sortier-Auswahl (Relevanz, neueste, älteste). Regel und Komponente sind
dieselben wie in der Explorer-Trefferliste (`lib/treffer-gruppen.ts`,
`app/components/TrefferGruppen.tsx`) — eine Regel, zwei Ausgabewege.
Zwei Punkte dazu:

- **Die Anwesenheitsnennungen bleiben eine zweite Achse**, keine Gruppe neben
  den Arten. Die Art ist eine gesicherte Indexangabe, die Anwesenheit eine
  Schätzung; beides auf eine Ebene zu legen würde den Vorbehalt verwischen und
  ihn in jede Gruppe tragen. Der eingeklappte Anwesenheitsbereich enthält
  deshalb seinerseits die Art-Gruppen.
- **Art und Datum eines Vorlagen-Treffers holt `POST /api/vorlagen-meta` nach**
  (Join über die PDF-URL, s. [daten-und-caching.md](daten-und-caching.md)). Der
  Treffer selbst trägt beides nicht — die FTS-Tabelle hat diese Spalten nicht.
  Fällt die Route aus, landen diese Treffer sichtbar in der Gruppe „Vorlagen,
  Art nicht ermittelt", und darüber steht, warum; erfunden wird keine Art.

### `/vorlage/<slug>/<sourceId>` ist die Detailseite einer Vorlage

(seit
2026-08-12). Sie existiert, weil die Vorlage bis dahin die **einzige Entität
ohne eigene URL** war: Sitzung, Person und Thema hatten längst Detailseiten,
eine Vorlage war nur als Karte in einer gefilterten Explorer-Liste erreichbar
und damit nicht verlinkbar. Genau daran scheiterte die Abo-Benachrichtigung:
ihr Dokumenttitel zeigte auf `pdf_view_url`, also auf die rohe Kopie im
GCS-Bucket, und der Klick lud die Datei herunter, statt in den Ratsmonitor zu
führen. Fünf Punkte, die nicht aus dem Code folgen:
1. **Die Seite zeigt dieselbe Karte wie der Explorer** —
   `app/components/VorlageCard.tsx`, aus `explorer-client.tsx` herausgelöst
   (Muster wie `Summary.tsx`), zusammen mit `app/components/GremiumPopover.tsx`
   und `lib/city-colors.ts`. Bewusst **kein zweiter Seitenkopf** darüber: die
   Karte trägt Kommune, Vorlagennummer, Art, Datum, Titel und
   Kurzzusammenfassung schon, ein Kopf würde alles doppeln. Wer die Karte
   ändert, ändert beide Orte gleichzeitig — genau der Zweck.
2. **Der 6-MB-Index bleibt auf dem Server.** `page.tsx` sucht den einen
   Eintrag per `find` im gecachten Index; an den Client gehen nur dieser
   Eintrag, seine Summary-Segmente, seine Themen-Chips und die Gremien des
   Portals als **Array** (eine `Map` überlebt die RSC-Grenze nicht).
3. **Der Rückweg heißt „Im Explorer anzeigen" und sucht die
   VORLAGENNUMMER**, nicht die interne Id (`zumExplorerHref` in
   `lib/vorlage-detail.ts`): der Metadaten-Haystack des Explorers kennt die Id
   gar nicht, ein Link mit ihr liefe in null Treffer. Genau dieser Fehler
   steckte im Fallback `linkFuerTop` der Sitzungsseite und ist mit behoben.
   Kein `router.back()` — der Einstieg kommt aus einer Mail, es gibt keine
   History. Die Id↔Pfad-Umrechnung liegt geteilt in `lib/id-pfad.ts`
   (Python-Zwilling: `abo_mail._pfad_aus_id`).
4. **Der Betreff ist auf der Detailseite die `h1`, im Explorer die `h3`** —
   dieselbe Komponente, zwei Ausprägungen (`titelDarstellung` in
   `lib/vorlage-detail.ts`, CSS `.card h1`). Die Karte kam aus der
   Trefferliste, und mit ihr die `h3`: `/vorlage/…` war damit die einzige
   Detailseite der App **ohne Überschrift**, während `/person` und
   `/sitzung` längst eine hatten. Auf der Seite verlinkt der Titel bewusst
   **nicht** (er zeigte auf sich selbst).
5. **Kommt man von einer Sitzung, führt eine TOP-Leiste zur vorigen und
   nächsten Vorlage** (seit 2026-09-29, `lib/top-navigation.ts`,
   `top-nav-leiste.tsx`; auch per Pfeiltaste, dazu der Weg zurück zur
   Sitzung). Die ISR-Seite weiß nicht, woher jemand kommt, und ein
   `searchParams` im Server-Teil machte sie still dynamisch. Deshalb legt die
   Sitzungsseite ihre geordnete Vorlagen-TOP-Liste je Sitzungs-Id im
   `sessionStorage` ab, und ihr Link trägt `?aus=<sitzung-id>` (eine Vorlage
   steht oft auf mehreren Tagesordnungen, welche gemeint ist, weiß nur der
   Klick). Ohne `?aus=` oder ohne gemerkten Eintrag (Direktaufruf, Suche,
   Mail) erscheint keine Leiste. Ein neuer Link von der Sitzung auf eine
   Vorlage läuft über `mitSitzungsKontext`.

### Der Termin in der Beratungsfolge führt auf die Tagesordnung der Sitzung

(seit 2026-08-24, `lib/sitzungs-lookup.ts`). Seit die Beratungsfolge Termine
trägt, ist der Termin die interessanteste Angabe der Zeile — und war eine
Sackgasse: die Tagesordnung derselben Sitzung liegt im Ratsmonitor längst, nur
führte nichts dorthin. Gejoint wird über **(Kommune, Gremium,
Tag)**, denselben Schlüssel, mit dem `beratungstermine.py` im Pipeline-Repo
die Termine auflöst; der Beratungsschritt im Index trägt keine Sitzungs-Id
(die internen OParl-Join-Schlüssel hält `s3index` bewusst aus `explorer.json`
heraus, die HTML-Familien haben nie eine). Fünf Punkte, die man dem Code nicht
ansieht:
1. **Verlinkt wird NUR, wo eine Tagesordnung erfasst ist** — nicht schon, wo
   die Sitzung überhaupt bekannt ist. Der Termin verspricht die Tagesordnung,
   also muss er sie liefern; eine Sitzungsseite mit bloß einem Protokoll-PDF
   ist das nicht. Der Preis war bekannt, als die Regel gesetzt wurde
   (bewusste Entscheidung, gemessen am Live-Index 2026-08-24):
   Tagesordnung ODER Dokumente wären **4.346 von 6.958** Terminen (62,5 %),
   nur Tagesordnung sind **170** (2,4 %, 161 Vorlagen, 56 Sitzungen).
2. **Faktisch ist der Link damit ein Feature für KÜNFTIGE Sitzungen.** Der
   Grund für den Absturz ist nicht der Namens-Join, sondern die Datenlage:
   `sitzungen.json` führt eine Tagesordnung nur, wo der Kalender-Job sie
   geholt hat, und der schaut ausschließlich nach vorn — genau der Fall „was
   steht am 27.08. an". Vergangene Sitzungen bleiben unverlinkt, bis die
   Tagesordnungen rückwirkend erfasst werden. Wer das angeht, verbessert
   zugleich den Beschluss-Status (dessen Kategorie „beraten, Ergebnis offen"
   hat dieselbe Wurzel).
3. **Kein Treffer heißt kein Link**, nicht etwa ein Weg ins RIS: das Datum
   bleibt schlichter Text (gleiche Haltung wie `linkFuerTop`). Ebenso bei zwei
   Sitzungen desselben Gremiums am selben Tag — bei Mehrdeutigkeit kein
   Treffer, wie überall in diesem Repo.
4. **Normalisiert wird nur, was sicher dasselbe meint**: „Sitzung des …"-Präfix
   und ein angehängter Sitzungszähler („Verwaltungsausschuss, 2/2026")
   fallen weg. Eine Genitiv-Regel („Sitzung des Ausschusses" → „Ausschuss")
   wurde gemessen und wieder verworfen: **null** zusätzliche Treffer.
5. **Die Detailseite bekommt keinen Index, sondern nur ihre eigenen Treffer**
   (`sitzungsTermineFuer` → schlichtes Objekt, weil eine `Map` die RSC-Grenze
   nicht überlebt; der Client baut daraus wieder eine). `sitzungen.json` ist
   knapp 1 MB und wächst mit dem Archiv — dieselbe Regel wie beim
   6-MB-Vorlagen-Index. Der Explorer hat den Index ohnehin im Client (für die
   Sitzungsdokument-Sektion) und baut die Karte dort per `useMemo`.


### Die Sitzungsseite führt die Vorschau aus der Einladung (seit 2026-09-16)
Über der Tagesordnung steht die Kachel „Worum es geht" mit der Vorschau aus `data/sitzungs-summaries.json` und einem Link auf das Einladungs-PDF. Drei Entscheidungen dahinter:
- **Die Überschrift nennt die Quelle** („aus der Einladung"). Die Vorschau beschreibt den Stand der Einladung; die Tagesordnung darunter kann aktueller sein, weil der Sitzungskalender-Job `tops` mehrmals täglich nachzieht, der Vorschau-Fingerprint sie aber bewusst ignoriert (sonst entstünden bis zu 795 Vorschauen pro Tag neu).
- **„Neu erstellen" seit dem 17.09.2026, über eine EIGENE Route.** Die Kachel rendert die Vorschau jetzt mit `<Summary art="sitzung">` statt selbst über `parseBold` — dieselbe Komponente wie Explorer-Karte und Heute-Feed, sonst erbt den Knopf nur der zuerst gebaute Ausgabeweg. `/api/regenerate-summary` sucht die Id in `explorer.json` und kennt nur Vorlagen; zuständig ist deshalb `/api/regenerate-sitzungs-summary` mit eigenem Prompt-Artefakt (`data/sitzungs-prompt.json`), eigenem Input-Bau (`lib/sitzungs-summary-input`) und eigenem Speicherort. Es gibt dort nur EINEN Anlass: eine fehlende Vorschau lässt sich nicht auf Zuruf nachholen, weil die Route den `fingerprint` des letzten Pipeline-Laufs nicht kennt — sie schreibt ihn unverändert durch, statt ihn neu abzuleiten.
- **Welche Dokumente die Vorschau speisen, entscheidet `lib/sitzung-detail.einladungsDokumente`**, nicht die Ansicht — sonst erbt die Doktyp-Regel nur der zuerst gebaute Ausgabeweg.

**Seit dem 17.09.2026 trägt der Heute-Feed die Vorschau mit.** `app/page.tsx` lädt `getSitzungsVorschauen()` zusätzlich (eigenes schlankes Artefakt, geht NICHT durch `explorer.json` und kostet die Auslieferung deshalb nichts), `lib/heute.baueFeed` hängt den Text an — aber nur an die Doktypen, die die Sitzung ANKÜNDIGEN (`einladung`, `tagesordnung`, Menge `KUENDIGT_AN`). Über einer Niederschrift gelesen behauptete derselbe Satz („steht im Mittelpunkt") etwas Falsches über eine gelaufene Sitzung. `lib/summary-ui.zusammenfassungsDoc` gibt für Sitzungsdokumente nicht mehr `null` zurück, sondern ein Dokument mit `art: "sitzung"`; daran erkennt `<Summary>`, dass `id` eine Sitzungs-Id ist und ein „Neu erstellen" nicht auf `/api/regenerate-summary` gehört.

### Ein Dokumenttitel führt IMMER auf seine Detailseite, nie ins rohe PDF

(seit 2026-08-13). Vorher landete derselbe Klick je nach Herkunft woanders:
aus der Abo-Mail auf `pdf_view_url` (der ursprüngliche Fehlerbericht), im
Explorer war der Titel gar kein Link, und auf Heute führte er auf
`/pdf?src=…`. Gemessen vor dem Umbau: `/explorer` 400 × `/pdf`, 0 ×
`/vorlage/…`; jeder Feed-Titel auf Heute auf `/pdf`. Danach: `/explorer` 400
Karten → 400 Titel-Links auf `/vorlage/…`, Heute 40 Feed-Titel → 27 ×
`/vorlage/…` + 13 × `/sitzung/…`, **0 × `/pdf`**. Vier Punkte, die nicht aus
dem Code folgen:
1. **Die PDF-Wege bleiben, wo sie sind.** Die 400 `/pdf`-Links im Explorer
   sind die Knöpfe „PDF in neuem Tab öffnen" und die **Fundstellen-Sprünge**
   der Volltextsuche (`buildPdfHref` mit `q`/`stelle` — sie springen an die
   Textstelle im Dokument, das kann keine Detailseite leisten). Geändert
   wurde ausschließlich der **Titel**.
2. **Maßgeblich ist `quellId`, nicht `id`** (`feedZiel` in `lib/heute.ts`):
   Bei einem Sitzungsdokument ist `id` die Dokument-URL, nur `quellId` trägt
   die Sitzungs-Id. Wo keine Id-Form `<slug>:<source_id>` vorliegt
   (Alt-Einträge), bleibt der PDF-Weg als Rückfall — ein toter Titel wäre
   schlechter als der alte Weg.
3. **`prefetch={false}` an jedem dieser Links.** Next prefetcht Links beim
   Eintritt ins Sichtfeld; der Explorer zeigt bis zu 400 Karten gleichzeitig.
   Ohne die Bremse löst reines Scrollen hunderte RSC-Anfragen auf
   ISR-Detailseiten aus, von denen fast keine geöffnet wird.
4. **Der Kurzfassungstext einer Karte führt zum selben Ziel wie ihr Titel**
   (seit 2026-09-29, Prop `ziel` an `Summary.tsx`, Regel
   `lib/kurzfassung-klick.ts`): Heute- und Explorer-Karten übergeben es.
   Ein Klick-Handler statt `<a>`, weil der Text selbst Links trägt. Innere
   Links und Knöpfe, Textauswahl, Doppelklick, Alt- und Rechtsklick bleiben
   beim Browser, Cmd/Strg/Umschalt/Mittelklick öffnen einen neuen Tab.
   Vorlagenseite, Sitzungsseite und das Kurzfassungs-Popover der PDF-Leiste
   übergeben kein `ziel` und bleiben passiv.

### `/gremium/<slug>/<sourceId>` ist die Detailseite eines Gremiums (seit 2026-09-16)
Bis dahin war das Gremium die letzte Entität ohne eigene URL: erreichbar nur als Popover über einer Vorlagenkarte, im Personendossier blanker Text. Zwei Anforderungen aus dem Testbetrieb treffen sich hier: aufgelistete Gremien sollen als Link aufrufbar sein, und ein Gremium soll sich in seiner Zusammensetzung zum Zeitpunkt des Vorgangs zeigen lassen, mit Absprung auf die aktuelle und gegebenenfalls frühere Besetzung.
`?stand=YYYY-MM-DD` ist dieser Zeitbezug. **Die Seite exportiert deshalb kein `revalidate`**: ISR cacht nach Pfad, nicht nach Query — ein Stichtag aus dem Cache wäre der Stichtag des ersten Besuchers. Teuer ist das nicht, alle Loader bedienen sich aus ihrem modul-lokalen TTL-Cache. Der Stichtag steht auch **nicht** in `lib/url-state.ts`: `FILTER_PARAMS` speist die Umleitung alter `/`-Links auf `/explorer`, und `/?stand=…` liefe damit fälschlich dorthin. Ein unbrauchbarer Wert fällt still auf den heutigen Stand zurück (`standAusQuery`) statt eine Fehlerseite zu zeigen — der Wert kommt aus Lesezeichen und Copy-Paste.
Wer hierher verlinkt, und mit welchem Stichtag:
- **Personendossier** (`PersonProfile.GremienTabelle`): „Aktuelle Gremien" ohne Stand (das ist die Wahrheit für „aktuell"), „Frühere Gremien" mit `stand = m.bis` — dem letzten Tag, an dem diese Person dem Gremium angehörte. Sie steht dort dann selbst mit in der Liste. `m.gremium_id` ist byte-gleich mit `Gremium.id`, der Link braucht also kein Namens-Matching.
- **Gremien-Popover** (Explorer, Vorlagenseite): mit dem Datum der Beratungsstation, aber nur wenn es für dieses Gremium überhaupt eine datierte Historie gibt (`historieMoeglich`) — sonst führte der Link auf dieselbe Liste mit einem Datum in der Adresszeile.
- **Sitzungs-Seitenspalte**: mit dem Sitzungsdatum.
- **Gremien-Steckbrief** im Explorer: ohne Stand. Er hängt am FILTER, dort gibt es keinen Zeitpunkt, gegen den sich etwas prüfen ließe — dieselbe Begründung, aus der er dem Popover kein Datum mitgibt.
**Was die Seite zeigt, entscheidet sie nicht selbst.** `lib/gremien-stand.besetzungZumStand` ist die eine Regel für alle sechs Ausgabewege (Popover ×2, Seitenspalte, Steckbrief, diese Seite, Dossier-Link) und liefert Liste, Überschrift und den Satz daneben. Die Historie bleibt dabei auf dem SERVER (`lib/gremien-historie-data.ts`, eine Datei je Kommune); an den Client geht nur die aufgelöste Liste EINES Gremiums zu EINEM Stichtag. Das Popover lädt sie bewusst **nicht**: es steckt im Explorer in bis zu 400 Karten, und nur 186 von 1.318 Gremien hätten überhaupt etwas nachzuladen — es bietet stattdessen den Sprung hierher an.
Die Seite erbt Kopf, Raster und Seitenspalte von der Sitzungsseite (`.sitz-kopf`, `.sitz-grid`, `.sitz-sp`); eigen ist nur die Stand-Umschaltung (`.gremium-staende`, Links statt Knöpfe — jeder Stand ist eine eigene, teilbare Adresse). Die Mitgliederliste teilen sich beide über `app/components/MitgliederListe.tsx`; eine Kopie wäre der vierte Speiseweg derselben Regel gewesen. Navigation: `/gremium/` hängt in `NEBENPFADE` an `/personen` — man kommt aus der Dossier-Tabelle hierher, nicht aus dem Explorer.

### Die Beratungsfolge sortiert chronologisch und hält undatierte Plätze frei (seit 2026-09-16)
`sortiereBeratungen` sortierte bis dahin **nur, wenn jede Station einen Termin trug**. Die Schutzregel galt den HTML-Quellen, bei denen die Tabellenreihenfolge die echte Kette ist: eine noch nicht terminierte Station hat dort ihren Platz, und ans Ende sortiert wäre sie schlechter aufgehoben.
Sie schaltete die Sortierung aber ausgerechnet dort ab, wo sie gebraucht wird: Fast alle Vorlagen mit einer Station ohne Termin kamen aus einer OParl-Quelle, der einzigen, deren Reihenfolge nichts wert ist (OParl liefert `consultation[]` ohne Ordnung). Ursache dort ist der nichtöffentliche Verwaltungsausschuss, der strukturell nie einen Termin bekommt (s. `../../docs/sitzungen-termine.md`). Gemeldet wurde es an einer Vorlage, die die Kenntnisnahme vor der Vorberatung zeigte und die Entscheidung des Rates dazwischen.
Jetzt werden die **datierten** Stationen chronologisch sortiert und füllen die Plätze, auf denen datierte Stationen standen; jede Station ohne Termin behält ihren Quell-Platz. Für eine saubere HTML-Tabelle ist das ein No-Op, für OParl richtet es die Kette, und erfunden wird kein Datum. Die Regel liegt weiterhin im Frontend statt in Python: sie ordnet nur an, was ohnehin im Index steht, und ein Python-Umbau bräuchte zusätzlich einen Reparaturlauf über den Bestand (`s3index.patch_beratungen`), weil der Rebuild-Merge additiv ist.

### Der Gremien-Steckbrief führt die Sitzungshistorie (seit 2026-09-23)
Redaktionsbitte: wer im Explorer nach einem Gremium filtert, will sehen, wann es im Suchzeitraum getagt hat, und auf die Sitzungsseite springen. Vorher ging das nur über Sitzungsdokumente → Einladung → aufklappen → „Zur Sitzung". Logik in `lib/gremium-sitzungen.ts`, Anzeige `SitzungsHistorie` im Steckbrief.
- **Zuordnung = die der Sitzungsseite** (`matchGremium` mit Namensvarianten und Kommune), verglichen wird der NAME des Treffers, nicht die Id: die Filter-Option steht je Name für alle gleichnamigen Gremien eines Portals. Eine Amtsportal-Sitzung ohne Kommune fällt deshalb heraus, während der namensbasierte Vorlagenfilter sie mitnimmt. Die Gemeinde-Eingrenzung wirkt wie bei `sdokPreds.gemeinde`, die Doktyp-Pillen wirken nicht (eine Sitzung ohne Protokoll hat trotzdem getagt).
- **Das Archiv-Fenster steht in der Überschrift.** Reicht der Zeitraum vor den `schnitt` und ist das Archiv nicht geladen, heißt sie „Sitzungen seit <Monat>" statt „im gewählten Zeitraum", und der Leerzustand verweist aufs Archiv.

### „In Google Kalender eintragen" (seit 2026-09-23)
Ein Link auf Googles Vorlage-URL (`action=TEMPLATE`), kein OAuth: Google öffnet den Termin vorausgefüllt, gespeichert wird dort. `authuser=<Login-Mail>` lenkt ihn ins Redaktionskonto; deshalb trägt der Link `PRIVAT` (der href enthält die Adresse, `replay-privat.test.ts` prüft das).
- **Drei Ausgabewege, eine Regel.** Sitzungsseite (Knopf im Kopf), Startseite (Symbol je Zeile in „Anstehende Sitzungen") und Vorlagenseite (Symbol an jeder anstehenden Beratung) liefern nur eine `KalenderEingabe`; Titel, Dauer, Beschreibung und URL baut `lib/kalender-eintrag.ts`. Wer einen vierten Weg anschließt, baut ebenfalls nur die Eingabe.
- **Gerendert wird nach dem Mount** (`app/components/KalenderEintragLink.tsx`): Rück-Link über `location.origin`, Konto aus der Session, „heute" aus dem Browser. Die Seiten sind ISR-gecacht, ein Server-„heute" böte sonst vergangene Termine an.
- **Payload:** die Startseite bekommt je Zeile nur `ort`, `oeffentlich`, `topsAnzahl`, `topsStand`, keine TOP-Liste. Die Vorlagenseite löst die Termine auf dem Server auf (`kalenderTermineFuerVorlage`), und zwar gegen JEDE bekannte Sitzung, nicht nur gegen die mit Tagesordnung wie der Termin-Link; der Explorer bekommt `kalenderTermine` nie.
- **Heuristiken, im Eintrag benannt:** Ende = Beginn + 3 h bei Rat/Kreistag/Gemeindevertretung (erstes Wort des Gremiumsnamens), sonst + 2 h, Zusatz „Ende geschätzt"; ohne Uhrzeit ganztägig mit Hinweis. Die Tagesordnung wird gekürzt, bis die kodierte URL unter 6.000 Zeichen liegt, mit „… und N weitere Punkte".
