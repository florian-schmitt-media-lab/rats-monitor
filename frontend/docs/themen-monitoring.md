# Abos (`/abos`): Themen-, Personen- und Gremien-Abos

> Lesen vor Arbeit an der Seite „Abos", an einem Themen-, Personen- oder
> Gremien-Abo oder am Draht zum Abo-Dienst.

**Seit 2026-10-07 heißt der Bereich „Abos"** (`app/abos/`, ersetzt „Meine
Themen"). Drei Kacheln sind die Reiter (`?art=gremien|themen|personen`, Logik in
`lib/abos-uebersicht.ts`). Die Themen-Tafel ist die frühere Seite
`/themen-monitoring` als `ThemenListe` (`app/themen-monitoring/themen-liste.tsx`),
die Personen-Tafel `BeobachteteUebersicht`. Gremien- und Sitzungs-Abos: Knopf
`GremienAboKnopf` auf Gremium- und Sitzungsseite (Ein-Klick-Abo mit
Standardwerten, Panel mit „Anpassen"), Einstellungen `GremienAboEinstellungen`
(sofort speichernd), Anzeige-Logik `lib/abo-gremien.ts`, Zustand im
`BeobachtetProvider` (Alias `useAbos`). Die Fachregeln (Matching, „was ist neu",
Takte, Sammelmail, Abmeldung je Adresse) stehen in `../../docs/gremien-abo.md`.
Was unten über „Meine Themen" steht, gilt für die Themen-Tafel weiter. Die Fachlogik liegt komplett in Python (Pipeline-Repo,
> `../../docs/themen-abo-plan.md`); hier steht nur, was das Frontend davon trägt.

- `NEXT_PUBLIC_ABO_SERVICE_URL` — Basis-URL des **Abo-Dienstes** (Python, Cloud Run
  `ratsmonitor-abo`; lokaler Prototyp `abo_service.py` auf
  `http://127.0.0.1:5055`) für die Closed-Beta-Seite
  **`/themen-monitoring`** — in der Oberfläche **„Meine Themen"** (Themen-Abo: Satz → Suchregel → Vorschau → Abo mit
  Mailzustellung). Die Seite ruft den Dienst **direkt aus dem Browser** auf
  (Muster `NEXT_PUBLIC_SEARCH_URL`), **nicht** über eine Next-API-Route: eine
  Vorschau dauert 40 bis 90 Sekunden und liefe in das Zeitlimit einer
  Vercel-Funktion. Deshalb braucht der Dienst die Frontend-Origins in seiner
  CORS-Allowlist (`ABO_CORS_ORIGINS`). Bewusst **kein** hartkodierter Fallback
  wie bei `search-url.ts`: fehlt die Var, zeigt die Seite einen erklärenden
  Hinweis statt eines Fehlers (`dienstKonfiguriert` in `lib/abo.ts`). Sie trägt
  seit 2026-08-07 den Kopfleisten-Eintrag „Meine Themen" (vorher unlisted),
  bleibt aber `metadata.robots = { index:false, follow:false }` und bewusst
  **ohne Login-Gate**; sie steht auch nicht im Proxy-Matcher. Reine Logik (Normalisierung der Dienst-Antworten,
  Chip-Gruppierung der Regel, Fehlerauswahl, Ladehinweise) liegt getestet in
  `lib/abo.ts` (`lib/abo.test.ts`) — **KEINE Fachlogik im Frontend**, die liegt
  komplett in Python.

**Lokal startet `pnpm dev` den Abo-Dienst mit** (`scripts/dev.mjs`, nur Next:
`pnpm dev:nur-next`). Vorher ergänzt `abo_testdaten.py` den lokalen Speicher
`.abo-daten/abos.json` um Testthemen in allen drei Reitern, für
`AUTH_ALLOWED_EMAILS`, `ABO_TESTDATEN_EMAILS` und `abnahme-claude@redaktion.example`. Die
Treffer sind echte Dokumente, per Stichwort gefunden, ohne KI-Urteil. Additiv
nach Id: lokal bearbeitete Testthemen bleiben, gelöschte kommen beim nächsten
Start wieder. Der Dienst läuft dabei immer mit `ABO_STORE=lokal`.

**Seit 2026-08-13 sind Verwalten und Anlegen zwei Seiten**:

### `/themen-monitoring` verwaltet.

Oben eine Eingabezeile, darunter drei
Reiter (Deine Themen · Themen der Redaktion · Beispiele) und je Thema eine
kompakte Karte (`themen-karte.tsx`, seit 2026-10-07):
- **„Bearbeiten" steht sichtbar im Kopf**, die selteneren Aktionen (Rückblick,
  Beispielmail, Sichtbarkeit, Löschen) im Menü „…" (`AktionsMenue`, echtes
  `role="menu"` mit Pfeiltasten aus `lib/menue-tastatur.ts`). Vorher lagen alle
  fünf in der Fußzeile der aufgeklappten Karte, unter der ganzen Dokumentenliste.
- **Löschen fragt einmal nach** (Rückfrage unter dem Menü, außerhalb der
  Menü-Rolle, Fokus auf „Abbrechen"). Vorher löschte der Knopf sofort; im Kopf
  nah bei „Bearbeiten" wäre ein Fehlgriff zu billig.
- **Die Trefferzahl ist der Aufklapper.** Ohne Rückblick steht dort der Knopf
  „90-Tage-Rückblick berechnen", während einer Rechnung der Laufhinweis, auch
  zugeklappt (`kartenLaufText`).
- **Kein `<details>` mehr:** Link, Menü und „angleichen" im Kopf wären in einem
  `<summary>` verschachtelte Bedienelemente. Der Leib wird nur offen gerendert.
- **Die Liste zeigt die neuesten Dokumente zuerst** (`sortiereNeuesteZuerst`,
  stabil). Der Dienst liefert Relevanz-Reihenfolge, und der Zustell-Lauf hängt
  neue Treffer hinten an; die Zeile über der Liste sagt „neueste zuerst" nur,
  weil das Frontend sortiert. Wer die Sortierung entfernt, entfernt den Satz.
Reine Logik in `lib/themen-karte.ts` (Test daneben).

### `/themen-monitoring/neu` legt an.

Der Flow (Satz → Regel → Vorschau →
Nachschärfen → Abonnieren) stand vorher als fünf Blöcke ÜBER der Liste und
drückte die eigentliche Arbeitsliste bei jedem Anlegen aus dem Bild. Hier
liegt die Vorschau **neben** der Regel, damit beim Nachschärfen beides
sichtbar bleibt.

**Die Vorschau ordnet ihr Ergebnis selbst ein** (seit 2026-09-29,
`lib/abo-vorschau-hinweis.ts`, in `VorschauSpalte` für Anlegen und Bearbeiten).
Anlass: oben stand „20 Treffer", und das war der Deckel der Vorschau, nicht die
Zahl; unten standen 0 bis 2 Treffer ohne Rat. Nur Anzeige über den Zahlen des
Abo-Diensts (`gefiltert`, `geprueft`), was ein Treffer ist, entscheidet Python.
- **Gedeckelt ist jede Zahl eine Untergrenze:** die Überschrift sagt „N Treffer
  unter den 20 relevantesten", passen alle geprüften, „mindestens 20 Treffer".
- **Breit** entscheidet die Hochrechnung (Anteil der geprüften × alle der Regel)
  ab `BREIT_AB_HOCHGERECHNET` = 100; der Text nennt nur gezählte Zahlen („davon
  passen 8"), nie die Schätzung, und rät zum Eingrenzen.
- **Eng** heißt bis `ENG_BIS` = 2 Treffer: ein Rat (Name des Vorhabens und Ort)
  plus ein Link in die Explorer-Suche mit dem Wort aus dem Satz, das in Gruppe 1
  der Regel steht. Steht keines dort, gibt es keinen Link.

### `/themen-monitoring/<id>/bearbeiten` ändert ein bestehendes Thema

(seit
2026-08-24) — Satz, Regel, Titel, Rhythmus. Aufbau und Layout spiegeln den
Anlege-Bildschirm; geteilt werden `RegelAnzeige` und `VorschauSpalte` aus
`teile.tsx` (vorher steckten beide in `neu-client.tsx`, kopiert wären sie
zweimal zu pflegen). Vier Punkte, die nicht aus dem Code folgen:
1. **Die natürlichsprachliche Bearbeitung ist derselbe Aufruf wie beim
   Anlegen** — `POST /entwurf` mit der GESPEICHERTEN Regel als `entwurf`
   und dem Wunsch als `hinweis`. Nur der Schreibpfad ist neu
   (`POST /abo/<id>/aendern`). Keine Fachlogik im Frontend: ob eine
   Änderung den Rückblick ungültig macht, entscheidet Python und sagt es
   in der Antwort (`regel_geaendert`).
2. **Der Satz wird beim Nachschärfen mit fortgeschrieben** und ersetzt den
   Formularstand. Gegen ihn prüft der Betrieb später jedes Dokument
   einzeln, nicht gegen die Regel. Bleibt er trotz Wunsch stehen, sagt der
   Bildschirm das ausdrücklich (`satzWurdeNichtFortgeschrieben`), statt es
   zu verschlucken — der Satz ist über „ändern" von Hand nachbesserbar.
3. **Das Titelfeld folgt dem Modell, bis jemand es anfasst**
   (`uebernimmModellTitel`): erkannt daran, dass im Feld noch der vorige
   Modelltitel steht. Eine eigene „berührt"-Markierung ginge beim Neuladen
   verloren und behauptete Handarbeit, wo nur der Cursor im Feld war.
4. **Speichern und Rückblick sind zwei Aufrufe**, nacheinander. Scheitert
   der Rückblick (Tageskontingent, Netz), bleibt die Änderung gespeichert
   und die Meldung sagt, wie man ihn in der Übersicht nachholt. Der Dienst
   hat den überholten Rückblick beim Speichern bereits geleert, es steht
   also nirgends eine Trefferliste zur alten Regel.
   Reine Regeln in `lib/themen-bearbeiten.ts` (`hatAenderung`,
   `speichernMoeglich`, `uebernimmModellTitel`,
   `satzWurdeNichtFortgeschrieben`), Einstieg als Link „Bearbeiten" im Kopf
   jeder Themen-Karte. Der Rückweg trägt Titel UND Id
   (`geaendertHref(titel, id)`): der Titel die Meldung, die Id den Chip
   „gerade geändert" an der Karte. Titel sind nicht eindeutig (eine übernommene
   Kopie heißt wie ihr Original); alte Links ohne `id` zeigen nur die Meldung. **`NEBENPFADE` deckt den Pfad schon per Präfix ab**
   (`"/themen-monitoring/"`); `lib/navigation.test.ts` hält das fest.

### Zwischen den Seiten reist nur die ADRESSE

, kein Zustand: der Satz als
`?satz=` hin, der Titel des angelegten Themas als `?neu=` zurück, der eines
geänderten als `?geaendert=` (die Übersicht zeigt beides als Bestätigung
und räumt es per `replaceState` weg). Reine Helfer dafür in `lib/themen-seite.ts`. Der Satz wird auf dem
**Server** aus `searchParams` gelesen — das erspart dem Client
`useSearchParams` und damit eine Suspense-Grenze. Kommt ein Satz mit, läuft
die Prüfung beim Mount von selbst los (der Klick ist ja schon gefallen).

### Der Abschnitt „Beobachtete Personen" ist raus

, ersatzlos und ohne
Umzugs-Hinweis: verwaltet werden sie auf `/personen`. Person-Abos liegen
aber weiterhin in derselben Dienst-Liste und müssen deshalb aktiv
**herausgefiltert** werden (`teileNachTyp`), sonst stünden sie ohne Regel
zwischen den Themen.

### `/themen-monitoring/neu` braucht seinen Eintrag in `NEBENPFADE`

(`lib/navigation.ts`), sonst verliert die Kopfleiste dort die Markierung:
`istAktiv` vergleicht ausdrücklich kein Präfix.
- Der gemeinsame Draht zum Dienst (Token, Aufruf-Pfad, Uhr,
  Fehlerbehandlung) liegt in `app/themen-monitoring/abo-dienst.ts`
  (`useAboDienst`), die geteilten Anzeige-Teile in `teile.tsx`. Beide Seiten
  brauchen dasselbe; kopiert wäre es zweimal zu pflegen.

**Die Abo-Liste hängt seit 2026-08-11 am Login, nicht mehr an der Adresse.**
Vorher war die Adresse selbst der „Schlüssel": `GET /abos?email=…` gab jede
Liste heraus, deren Adresse jemand erriet, und die einzige Bremse war, sie in
der Antwort zu maskieren (`s***@redaktion.example`). Das war eine Krücke, keine
Zugriffskontrolle. Mit dem Login-Zwang kennt Next die Adresse aus der Session
und kann sie beglaubigen.

**Der Weg:** Der Dienst wird weiterhin **direkt aus dem Browser** gerufen (eine
Vorschau dauert 40 bis 90 s und liefe in Vercels Funktions-Zeitlimit) — er
sieht die Anmeldung also nicht. Brücke ist ein kurzlebiges HMAC-Token:
`GET /api/abo-token` (hinter dem Login-Zwang) signiert die Session-Adresse mit
`ABO_AUTH_SECRET`, der Client hängt es als `Authorization: Bearer` an **jeden**
Dienst-Aufruf, der Dienst prüft Signatur und Ablauf. `lib/abo-token.ts` und
`abo_auth.py` im Pipeline-Repo sind **Zwillinge** — Format, Serialisierung und
Normalisierung müssen identisch bleiben; ein Golden-Token-Test in
`lib/abo-token.test.ts` hält beide zusammen. Drei Regeln, die nicht aus dem
Code folgen:
1. **Mit Token gewinnt das Token**, der `?email=`-Parameter wird ignoriert —
   sonst käme man mit dem eigenen Token an fremde Listen.
2. **Ohne `ABO_AUTH_SECRET` gilt KEIN Token.** Eine fehlende Env-Var darf nicht
   zu falschem Vertrauen führen; dann greift der alte Weg samt Maskierung.
3. **Ohne Token bleibt alles wie es war.** Die Alt-Abos aus der Zeit vor dem
   Login laufen unverändert weiter; sie brauchen keine Migration und tauchen
   auf, sobald sich ihr Besitzer anmeldet.

   Entfallen sind damit: `rm_abo_email` im localStorage, die Helfer
   `leseGemerkteEmail`/`merkeEmail`/`vergissEmail`, der Weg „andere Adresse
   verwenden" und das Eingabefeld für die Adresse (es zeigt sie nur noch an).

**Teilen, Übernehmen, Gebiet je Abo** (`lib/abo-teilen.ts` ↔ `abo_teilen.py`,
ebenfalls Zwillinge): Ein Abo trägt `geteilt` und `gebiet`. **Ein fehlendes
`geteilt` heißt privat** — Alt-Abos nachträglich für die ganze Redaktion zu
öffnen wäre ein Vertrauensbruch, ein Thema wie „Bauskandal Kommune X" verrät,
woran jemand arbeitet. Der Vorgabewert „angehakt" steht in der **Oberfläche**,
nicht im Dienst: wer den Dienst ohne das Feld ruft, hat sich nicht
entschieden. `GET /themen-geteilt` ist token-pflichtig (geteilt heißt „für die
Redaktion sichtbar", nicht „öffentlich") und liefert die Trefferliste des
**letzten Laufs** statt einer Live-Berechnung. „Übernehmen" ist **Kopieren**:
die Kopie trägt keinen Verweis aufs Original, weil der eine Kopplung
suggerierte, die es nicht gibt. `gebiet` ist ein Schnappschuss des
persönlichen Gebiets beim Anlegen, im selben Format wie im Profil (drei
Zustände, `gemeinde:`-Präfix, s. `lib/gebiet.ts`); weicht es später vom
persönlichen Gebiet ab, sagt die Liste das (`abweichungsHinweis`,
Mengenvergleich — die Auswahl-Reihenfolge ist bedeutungslos).

**Personen-Abos** (`typ: "person"`, `POST /abo-person`) liegen in derselben
Liste. Alt-Abos ohne `typ` sind Themen-Abos, deshalb wird positiv gefragt
(`istPersonAbo` in `lib/abo-person.ts` verlangt Typ **und** verwertbare
`person_id` — ein Abo ohne Id stünde sonst namenlos in der Liste).
Angelegt werden sie **nicht** auf der Themen-Seite, sondern im Dossier
(`app/components/PersonBeobachten.tsx`, Knopf „Person beobachten"; die Seite
`PersonProfile.tsx` bleibt Server-Component). Zwei Ankreuz-Auslösern,
beide voreingestellt an: „neue Dokumente nennen den Namen" und „Stammdaten
ändern sich". **Reine Anwesenheitsnennungen lösen keine Mail aus** — dieselbe
Heuristik wie im Dossier, die Python-Seite hält `fundstellen.py` als Zwilling
von `lib/fundstellen.ts`.

**Verwaltet werden sie seit 2026-10-07 unter `/abos`** (Kachel
„Mandatsträger", `BeobachteteUebersicht`). Die Mandatsträger-Seite zeigt nur
noch die Glocke an der Zeile, den Status-Filter „beobachtet" und die Kachel
„Beobachtet" ohne Auslöser-Schalter (frontend/docs/seiten-und-navigation.md,
`/personen`). Von 2026-08-12 bis dahin lag die Verwaltung auf `/personen`. Was davon geblieben ist:
1. **Glocke an der Zeile** (`.pers-glocke`), jetzt in
   `app/components/mandatstraeger/teile.tsx`.
2. **`BeobachteteUebersicht`**, heute in der Kachel „Mandatsträger" unter
   `/abos`. Auslöser sind
   **Schalter, kein Formular** — ein Klick stellt sofort um
   (`POST /abo/<id>/ausloeser`); den letzten verbleibenden Auslöser fängt
   schon die Oberfläche ab, der Dienst antwortet darauf zusätzlich 400.
   **Der Rhythmus steht an der KARTE, nicht in der Kopfzeile**: er hängt am
   einzelnen Abo, und schon eine zweite Beobachtung mit anderem Takt machte
   eine pauschale Zeile zur falschen Behauptung.
3. **Bänder** („3 neue Nennungen, zuletzt am 11.08.", „Neu im Gremium … —
   gemeldet am 01.08.") aus den `meldungen`, die der Zustell-Lauf ans Abo
   hängt. Sie tragen den **Zustell-Zeitpunkt**, nicht ein Dokumentdatum: ein
   Stammdaten-Ereignis hat keins. Fenster `NEU_FENSTER_TAGE = 21` (der Takt
   der Kommunalpolitik ist der Sitzungsrhythmus; ein Band, das nach zwei
   Tagen verschwindet, sähe kaum jemand).

**Die Karte „Beobachtete Personen" auf Heute zeigt eine Zeile je Person, ohne
den Anlass** (seit 2026-08-24). Die Zeile trägt Avatar,
Name und darunter „Fraktion · Kommune", rechts den Zähler der frischen
Meldungen; darüber trennen zwei Gruppenüberschriften „Neu in den letzten drei
Wochen" von „Ruhig". Fünf Punkte, die man dem Code nicht ansieht:
1. **Der Meldungstext ist bewusst raus.** In einer 340-px-Spalte war
   „Kreistag, 22.08.: Neubau der Kreisstraße 220" eine halbe Meldung — zu lang
   zum Überfliegen, zu kurz zum Verstehen — und kostete je Person eine zweite
   Zeile. Dass es etwas gab, sagt der Zähler; was es war, steht im Dossier,
   und dorthin führt der Name. `baender()` bleibt trotzdem: das Dossier und
   die Übersicht auf `/personen` zeigen weiter ganze Sätze.
2. **„Neu" heißt UNGELESEN, mit demselben Maßstab wie der Feed**
   (`teileNachUngelesen` → `lib/meldungen.istMeldungUngelesen`): letzter
   Besuch, tagesgenau mit `>=`, plus die ausdrücklich gemerkten
   Gelesen-Schlüssel (`MELDUNGEN_GELESEN_KEY`). Zwei Begriffe von „neu" in
   einer App wären ein Widerspruch, den niemand auflösen könnte. Beim
   allererten Besuch ist bewusst nichts neu.
2b. **Der Zähler ist ein LINK ins Dossier, und dort steht die Liste.** „10"
    war vorher eine Sackgasse: die gemeldeten Dokumente standen nirgends in
    der Oberfläche, nur in den Abo-Mails. Der Abschnitt „Seit du beobachtest"
    (`app/components/PersonMeldungen.tsx`) zeigt jede Meldung mit Weg zum
    Dokument — `lib/meldungen.meldungsZiel` unterscheidet die Vorlagen-Id von
    der Sitzungs-Id mit Doktyp-Fragment (`fuerstenau:2573#einladung`), eine
    Stammdaten-Meldung bekommt keinen Link. **Ansehen heißt gelesen**: der
    Abschnitt schreibt beim Erscheinen die Schlüssel weg, die Zahl auf Heute
    sinkt, die Liste bleibt aber VOLLSTÄNDIG stehen — sonst wäre der Weg vom
    Zähler dorthin eine Falle (klicken, und die Liste ist leer). Der Schlüssel
    trägt die Abo-Id: dasselbe Dokument kann zwei beobachtete Personen nennen.
3. **Ohne frische Meldung trägt die Ruhig-Überschrift ein Datum**
   („Ruhig seit dem 03.08.", `ruhigSeitSatz`): dann fehlt die Gruppe „Neu",
   und ein blankes „Ruhig" beschriebe plötzlich die ganze Karte statt einer
   Gruppe darin. Gab es nie eine Meldung, bleibt es bei „Ruhig" — ein Datum
   „seit deinem Abo" behauptete einen Zeitraum, in dem nie jemand hinsah.
4. **Ab sechs ruhigen Personen startet die Gruppe eingeklappt**
   (`ruhigStandardOffen`, `RUHIG_OFFEN_BIS = 5`), und der Knopf trägt bis zu
   vier ihrer Gesichter: eine bloße Zahl liest sich wie eine verschlossene
   Tür. Wer selbst umschaltet, dessen Wahl liegt im localStorage
   (`leseRuhigOffen`/`merkeRuhigOffen`) und schlägt die Mengenregel — sonst
   wäre derselbe Klick bei jedem Seitenwechsel fällig.
5. **Foto und Fraktion kommen über `/api/personen-stamm?ids=…`**, nicht über
   Props. Die Abos holt der Browser direkt beim Abo-Dienst; erst danach steht
   fest, WELCHE Personen die Karte zeigt, und `personen-index.json` (1.668
   Einträge) an jeden Client zu schicken wäre dieselbe Verschwendung wie beim
   6-MB-Vorlagen-Index. Die Route schneidet serverseitig aus dem ohnehin
   gecachten Index genau die gefragten Einträge (`lib/personen-stamm.ts`,
   `idsAusQuery` filtert gegen `isValidPersonId`). **Die Fraktion folgt der
   angezeigten Kommune** (`fraktion_je_kommune`), nicht `fraktionen[0]` — wer
   in zwei Kommunen sitzt, sitzt dort in verschiedenen Fraktionen. Fällt die
   Route aus, zeigt die Karte Initialen und lässt die Fraktion weg; sie bleibt
   benutzbar. Der Avatar ist `PersonFoto` und damit dieselbe Foto-Lupe wie im
   Dossier (neue Größen 26/32 px, Vorgabe bleibt 64).

**`BeobachtetProvider` liegt global in `app/layout.tsx`, lädt aber NICHTS von
sich aus.** Erst wenn eine Personen-Oberfläche `aktiviere()` ruft, holt er
Token und Abo-Liste. In `AppChrome` hätte derselbe Zustand jedem Besucher von
Heute, Explorer und PDF-Viewer zwei Aufrufe an den Abo-Dienst aufgedrückt;
global stehen muss er trotzdem, damit `/person/<id>` und das Explorer-Modal
denselben Stand sehen wie die Übersicht. Ohne ihn (kein Provider im Baum)
verhält sich `PersonBeobachten` wie vor dem Umbau — `useBeobachtet()` gibt
dann `null` zurück, das ist kein Fehler. Reine Logik in **`lib/beobachtet.ts`**
(`beobachtetePersonIds`, `baender`, `sortiereBeobachtete`; Tests
`lib/beobachtet.test.ts`).
