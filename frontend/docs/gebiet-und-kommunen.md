# Gebiet, Kommunen und Ämter

> Lesen vor Arbeit am Gebiets-Filter, an Kommunen-Zahlen, an der Aufschlüsselung
> von Ämtern und Samtgemeinden oder am Gebiets-Modal.

- **Kommunen-Zahl: eine Quelle, zwei Reichweiten, und die Auswahl-Ebene heißt
  anders**. Ohne eine gemeinsame Quelle stand dieselbe Frage an mehreren
  Stellen der App mit verschiedenen Zahlen, auch hartkodiert, und die
  Anmeldeseite zählte anders als Heute. Die Regeln:
1. **Kommune = `memberFacet(r) ?? stadtFacet(r)`**, gezählt ausschließlich in
   **`lib/kommunen-zahl.ts`**. Es gibt zwei Reichweiten: **gesamt** (alle
   erfassten Gebiete: Anmeldeseite, Regel-Chip von „Meine Themen") und **der
   sichtbare Datensatz** (der Explorer-Kopf zählt mit `zaehleKommunen`, ohne
   persönliche Eingrenzung also die Zahl des Gebiets). Heute nennt seit
   2026-09-29 keine Bestandszahl mehr. **Eine Gebietszahl steht nie ohne ihr
   Gebiet** („N Kommunen im Gebiet Landkreis Osnabrück (von M insgesamt)"). Die Nutzungs-Statistik zählt eine
   dritte Einheit, **Portale** (Slugs, `zaehlePortale`), und heißt auch so.
2. **Keine Zahl im Quelltext, keine eigene Zählung.**
   `lib/kommunen-zahl-anker.test.ts` wird rot, sobald außerhalb von
   `lib/kommunen-zahl.ts` `countKommunen` aufgerufen wird, eine Ziffer vor
   „Kommunen"/„Portale" steht oder eine Konstante `KOMMUNEN… = <Zahl>`
   entsteht (Ausnahme: der Changelog, der Tage beschreibt). Die Gesamt- und
   Portalzahl holen Seiten ohne Index-Bedarf über
   **`lib/kommunen-zahl-server.ts`** (eigener Stunden-TTL auf der ZAHL, nicht
   auf dem 6-MB-Index; am `/api/revalidate`-Webhook mit gebustet); auch Heute
   nimmt die Gesamtzahl von dort, damit sie mit der Anmeldeseite identisch
   ist. Lässt sie sich nicht ermitteln, formulieren die Seiten **ohne Zahl**
   statt zu raten. Anmeldeseite und `/themen-monitoring/neu` lesen
   `searchParams` und werden je Aufruf gerendert; die Frische der Zahl trägt
   allein der Stunden-TTL im Loader. Eine dieser Seiten auf reine Statik zu
   stellen hieße, den Build-Stand einzufrieren, also wieder eine Konstante.
3. **Städte und Samtgemeinden sind eine andere EBENE, keine andere Meinung.**
   Das Gebiet wird über **Städte und Samtgemeinden** gewählt (die
   Samtgemeinde Bersenbrück ist ein Eintrag, aber mehrere Kommunen). Genau darum heißt diese Ebene jetzt
   überall so (`staedteWort` in `lib/gebiet.ts`, mit Dativform für „x von y")
   — im Explorer-Filter, in „Dein Gebiet" auf Heute und im Gebiets-Modal.
   Eine der beiden Zahlen zu verstecken hätte den Widerspruch nur
   unsichtbar gemacht.
4. **Ein Amt zählt so viele Kommunen, wie es Gemeinden führt, und das ist
   die richtige Zahl** (seit 2026-08-25, s. den nächsten Punkt). Das Amt
   Itzehoe-Land ist eine Amts-Pille, aber 20 Gemeinden, und die Gesamtzahl
   springt entsprechend, sobald ein Amt im Bestand aufgeschlüsselt ist. Das
   ist keine Störung. Steht die Zahl in Texten außerhalb der App, muss sie
   dort mitwandern.
5. **Die Zahl muss über beide Datenstände stabil sein.** In `explorer.json`
   ist `kommune` bei einem Teil der Vorlagen `null` und wird pipelineseitig
   auf den Portal-Namen nachgefüllt; `memberFacet ?? stadtFacet` liefert in
   beiden Ständen dieselbe Menge. `lib/kommunen-zahl.test.ts` hält das fest,
   zusammen mit „eine neue Kommune erhöht die Zahl um genau eins".

- **Ein AMT wird aus den DATEN aufgeschlüsselt, eine Samtgemeinde aus einer
  Liste (seit 2026-08-25).** Die schleswig-holsteinischen Ämter (heute Amt
  Landschaft Sylt und Amt Itzehoe-Land, `AMT_SLUGS` in `lib/filter-sort.ts`)
  sind fachlich dasselbe wie eine Samtgemeinde: ein Portal, das die Gremien
  vieler eigenständiger Gemeinden trägt, oft deutlich breiter (Amt
  Itzehoe-Land: 20 Gemeinden). Ohne Aufschlüsselung bekäme eine Redakteurin,
  die für eine einzelne Gemeinde zuständig ist, entweder das ganze Amt oder
  nichts. Sechs Dinge, die man dem Code nicht ansieht:
1. **Die Mitgliederliste LÄSST sich nicht verdrahten.** Nicht jede
   Amts-Registry der Pipeline führt Gemeindenamen (`itzehoeland` ja,
   `amtsylt` nicht: dort leitet die Pipeline die Kommune zur LAUFZEIT aus
   Gremiumsname, Mandant oder Körperschaft ab). Eine abgeschriebene Liste
   wäre nach der nächsten Fusion falsch. Fest verdrahtet ist deshalb allein
   die PORTAL-Identität (`AMT_SLUGS` in `lib/filter-sort.ts`) — so stabil wie
   die Adresse des RIS —, die Mitglieder kommen aus den Records
   (`baueAufschluesselung`).
2. **`FESTE_AUFSCHLUESSELUNG` ist der Rückfall, nicht der Sonderfall.** Wo
   keine Records vorliegen, gilt sie, und ein Amt erscheint dort als
   gewöhnliche Stadt-Pille — nie als Amt mit null Gemeinden, das sich nicht
   auswählen lässt. Für ein Amt mitten im Backfill ist genau das der
   Live-Zustand.
3. **Unter zwei Mitgliedern wird nicht aufgeschlüsselt** (`MIN_MITGLIEDER`).
   Am Anfang eines Backfills stammen die ersten Vorlagen eines Portals oft
   alle aus derselben Gemeinde; ein einzelner Unter-Chip grenzt nichts ein.
4. **Die Amtsebene steht vorn, aber nur wenn es sie gibt.** Führt ein Amt
   keine eigene Vorlage (alle tragen eine Gemeinde), wäre ein Chip „Amt
   (Verwaltung)" mit 0 Treffern eine leere Behauptung über die Quelle.
   Dahinter die Gemeinden alphabetisch; eine gepflegte Reihenfolge wie bei den
   Samtgemeinden („SG, Stadt, Gemeinden") gäbe es datengetrieben nicht.
5. **`samtgemeindeShort` kürzt ein Amt NICHT.** Ein Amt heißt oft wie eine
   seiner Mitgliedsgemeinden, oder sein Name ist für sich kein Ortsname
   („Landschaft Sylt", „Itzehoe-Land"). Die Überschrift der Unter-Chip-Zeile
   liefert deshalb `unterChipUeberschrift` als ganzen Satz („Gemeinden in
   Bersenbrück" vs. „Gemeinden im Amt Itzehoe-Land"), die Präposition muss
   mitwandern.
6. **Wo das Top bekannt ist, braucht die Anzeige gar keine Registry**
   (`memberDisplayIn`): die Verwaltungsebene trägt in den Daten IMMER den
   Namen ihrer Top-Facette, ein Vergleich genügt. Das ist der Weg, auf dem
   auch das Gebiets-Modal ohne Records auskommt.
   Die drei Samtgemeinden bleiben unverändert — ihre festen Listen, ihre
   Reihenfolge, ihre vollständige Aufzählung im Modal (dafür steht der Deckel in
   `mitgliederSatz` auf 5, der Mitgliederzahl von Bersenbrück). Verbraucher ohne
   Records bekommen die Aufschlüsselung INJIZIERT statt importiert:
   `KommunenVisibility` über die Prop `mitgliederVon` aus dem Explorer,
   `heute-client` über `HeuteGebietsDaten.mitglieder` aus `app/page.tsx`,
   `gebiet-client` wie bisher über `kommunen: KommuneMitMitgliedern[]` (das
   `kommunenAus` jetzt datengetrieben füllt). Nichts davon reist zusätzlich mit
   dem 8,4-MB-Index: es sind `useMemo`-Ableitungen über die ohnehin geladenen
   Records bzw. unter 3 KB Namen auf Heute. Tests: `lib/filter-sort.test.ts`,
   `lib/kommunen-liste.test.ts`.

- **In einem Amt entscheidet der Gremiumsname NICHT, wessen Besetzung gezeigt
  wird (seit 2026-08-25).** Die Mitglieder-Seitenspalte der Sitzungsseite und
  die verlinkte Beratungsfolge verbinden Sitzung und Stammdaten über den
  Gremiumsnamen (`matchGremium`). In einem Amtsportal ist der aber nicht
  eindeutig: jede Mitgliedsgemeinde hat ihre „Gemeindevertretung", oft auch
  ihren „Rechnungsprüfungsausschuss" oder „Wahlprüfungsausschuss". Ein
  Namens-Join zeigte dort die Mitglieder einer FREMDEN
  Gemeinde — nicht etwa gar keine, und das ist der Unterschied, um den es geht:
  eine falsche Besetzung sieht richtig aus, eine fehlende sieht man. Vier Dinge,
  die man dem Code nicht ansieht:
1. **`buildGremiumLookup` kürt keinen Gewinner mehr**, es sammelt alle
   Gleichnamigen (`GremiumLookup = Map<string, Gremium[]>`). Entschieden wird
   erst in `waehleGremium`, das die Kommune kennt.
2. **Bei mehreren Kandidaten MIT Kommune zählt allein die Kommune.** Nennt die
   Sitzung keine, bleibt es beim Nicht-Treffer — die Projektregel „bei
   Mehrdeutigkeit kein Treffer".
3. **Ein EINZELNER Kandidat gewinnt weiterhin**, abgelehnt wird er nur, wenn
   beide Seiten eine Kommune nennen und sie sich widersprechen. Sonst zeigte
   eine Sitzung einer Gemeinde die Besetzung des gleichnamigen Gremiums einer
   anderen, bloß weil ihr eigenes Gremium in den Stammdaten fehlt.
4. **Die Ein-Kommune-Portale ändern sich nicht.** Dort trägt kein Gremium
   eine Kommune, und bei Namensgleichheit (etwa ein Ausschuss je
   Wahlperiode) entscheidet weiter die Besetzung. Die Wahrheit liegt in Python (`s3gremien.build_for_slug` gibt
   `kommune` nur aus, wenn gefüllt) — dieselbe Lehre wie bei `_partei_zusatz`
   und `aemter.py`: eine Regel, mehrere Ausgabewege.
   Tests: `lib/gremien.test.ts`.

### Das Gebiet ist exklusiv und steht im Profil (seit 2026-08-24).

Die App
kennt sieben GEBIETE (`lib/regionen.GebietKey`): Landkreis Osnabrück (Schlüssel
`osnabrueck`, Standard-Gebiet), Nordfriesland (Schlüssel `sh`, erfasst: Sylt),
Friesland/Wilhelmshaven, Emsland (erfasst: Papenburg), Kreis Pinneberg
(erfasst: Uetersen), Kreis Steinburg (erfasst: Amt Itzehoe-Land) und Landkreis
Aurich. Ein Gebiet, in dem keine Kommune mehr erfasst ist, fällt ganz weg
(`GebietKey`, `GEBIETE`, Labels, Karte). Die App zeigt immer nur EIN Gebiet:
es gibt keinen Lokalredakteur, der zugleich den Landkreis Osnabrück und
Friesland betreut. Die Wahl liegt als `preferences.region` im Profil (`null` =
nie beantwortet → es gilt `STANDARD_GEBIET`). Ein gespeicherter Schlüssel, den
es nicht mehr gibt, liest `parsePreferences` als `null` und verwirft die
Kommunen-Auswahl gleich mit, sonst zählte sie im Standard-Gebiet als „bewusst
alles abgewählt". `AppChrome` gibt die Wahl als `region` weiter, daneben
`regionGewaehlt` und `profilGeladen`. Neun Punkte, die man dem Code nicht
ansieht:
1. **Die Grenze ist eine EIGENE Stufe vor dem persönlichen Gebiet**
   (`applyRegion`), nicht in die Auswahl-Menge hineingerechnet. Der Grund ist
   `gebiet === null`: das heißt „alle Kommunen meines Gebiets" und muss eine
   morgen erst erfasste Kommune einschließen — eine vorab materialisierte
   Menge könnte das nie.
2. **Aufgezählt sind nur die NICHT-Standard-Gebiete** (`GEBIET_FACETTEN`, die
   Namen kommen aus den Platzhalter-Registries, nicht aus einer zweiten
   Liste). Was in keiner Liste steht, gehört zu Osnabrück. So erscheint eine
   neue Osnabrücker Kommune von selbst; der Preis ist, dass eine neue Kommune
   eines anderen Gebiets zunächst falsch bei Osnabrück landete — davor steht
   der Test in `regionen.test.ts`.
3. **„Erfasst" oder „geplant" entscheiden die DATEN**, nicht der Code:
   `gebietsReiter(alleTopFacetten)` ersetzt die Platzhalter-Liste eines
   Gebiets, sobald es Kommunen im Facettenstand hat. Der Anschluss einer
   Region ist damit ein Pipeline-Ereignis.
4. **Der Heute-Feed wird JE GEBIET gebaut und gekappt** (`app/page.tsx`,
   `gebiete: Record<GebietKey, HeuteGebietsDaten>`). Ein gemeinsamer Topf
   hätte einem Osnabrücker Redakteur genau die `FEED_ROHMENGE`-Plätze
   weggenommen, die Nordfriesland belegt — an manchen Tagen den halben Feed,
   unsichtbar. Dasselbe gilt für die anstehenden Sitzungen.
5. **Ein geteilter Link zeigt sein Gebiet, als Gastansicht** (seit
   2026-10-12, `lib/link-gebiet.ts`). Vorher gewann die Region: ein Link aus
   Friesland zeigte in Osnabrück „0 Personen", weil das fremde Gebiet gar nicht
   geladen war. Jetzt schreiben Explorer und Mandatsträger `?gebiet=` in jeden
   gefilterten Link; ein alter Link ohne den Parameter verrät sein Gebiet über
   die Kommunen (`stadt=` bzw. `kommune=`) und den Slug vor dem Gremium
   (Tabelle aus `/api/portal-gebiete`, nur bei Bedarf geholt). Als Hinweis
   zählt nur eine BEKANNTE Kommune (`gebietFuerFacetteBekannt`): das
   Auffangbecken von `gebietFuerFacette` machte aus jedem Tippfehler
   „Osnabrück". Zeigen die Angaben in verschiedene Gebiete, gilt das eigene.
   Die Seite lädt dann das Gebiet des Links, zeigt das Band
   `GastGebietHinweis` mit „Zu meinem Gebiet", ignoriert die eigene
   Kommunen-Auswahl und blendet die Wege ins Gebiets-Modal aus; das Profil
   bleibt unberührt. Ob Gast, misst `useLinkGebiet` vor dem Profil am
   Gerätespiegel, damit die Mandatsträger-Seite nicht aufs Profil wartet.
   Wechselt jemand währenddessen sein Gebiet in ein drittes, tritt der Link ab
   (URL ohne Gebiet und gebietsgebundene Filter). Die Aufräum-Stufe für
   fremde `staedte` bleibt: sie schneidet gegen das Gebiet des Links
   (`datenGebiet`), weiter erst mit `profilGeladen`.
6. **Volltext-Sitzungstreffer brauchen eine eigene Zeile.** Die
   Vorlagen-Treffer laufen über `data` und haben die Grenze schon hinter
   sich; die Sitzungstreffer kommen roh aus dem Such-Service, der keine
   Gebiete kennt.
7. **Ein Regionswechsel setzt die Kommunen-Auswahl zurück, das BESTÄTIGEN
   der eigenen Region nicht** (`setzeRegion` vergleicht die wirksame
   Region). Sonst verlöre am Go-Live-Tag jeder Bestandsnutzer seine Auswahl,
   nur weil er den Status quo bestätigt. Aus demselben Grund fragt die
   Gebietswahl vor jedem Wechsel nach (`GebietWahl`).
8. **Die einmalige Frage** („In welchem Gebiet arbeitest du?",
   `lib/gebiets-frage.ts`, Band auf Heute) erscheint nur bei ≥2 ERFASSTEN
   Gebieten — eine Frage mit einer möglichen Antwort ist keine Frage — und
   bietet nur erfasste Gebiete an; ein geplantes als Antwort hieße, jemanden
   auf eine leere App zu schicken. Bis zur Antwort gilt Osnabrück.
9. **Zwei Stellen filtern bewusst NICHT.** `lib/kommunen-zahl-server.ts`
   (Anmeldeseite, Regel-Chip) beschreibt den Bestand, nicht die persönliche
   Sicht, und hat keine Session. Und eine Region ohne erste Vorlage, aber mit
   Sitzungen, ist im Rollout-Fenster für niemanden sichtbar: sie zu zeigen
   hieße, sie einem Osnabrücker Redakteur zu zeigen. Der Vorlagen-Index
   bleibt die eine Quelle, aus der auch `kommunen-liste.kommunenAus` speist.
   Die Themen-Abos tragen das Gebiet als Schnappschuss mit (`aboGebietFuer` in
   `lib/abo-teilen.ts`): in einem aufgezählten Gebiet wird aus „keine Auswahl"
   die volle Facettenliste dieses Gebiets, in Osnabrück bleibt es `null`. Sonst
   bekäme ein Nordfriese Osnabrücker Vorlagen per MAIL — die sichtbarste Stelle
   überhaupt.

- Nutzer-Prefs (`hiddenStaedte`, `gebiet`, `gebietKommunenStand`, `region`,
  `theme`, `textgroesse`) liegen im **privaten** `FEEDBACK_GCS_BUCKET` unter
  `preferences/<sha256(email)>.json` (`lib/preferences-store.ts`, teilt Bucket +
  SA mit dem Feedback via `lib/gcs-private-bucket.ts`). Welches Feld beim
  Speichern aus Request oder Bestand kommt, regelt `mergePreferences` in
  `lib/preferences.ts`; ein neues Profilfeld wird dort eingetragen.

**Das Gebiet ist seit 2026-08-11 eine AUSWAHL-Liste (`gebiet`), keine
Ausblend-Liste mehr.** Die Ausblend-Liste konnte zwei Zustände nicht
unterscheiden, die fachlich weit auseinanderliegen: „hat noch nie etwas
gewählt" und „hat bewusst alles abgewählt" — beides war dort die leere Menge.
Daran hängen der Hinweis „du siehst gerade alle" auf Heute und der
Nachrück-Hinweis bei neu erfassten Kommunen. Drei Zustände:
`null` = nie gewählt = alle, `[]` = bewusst alles abgewählt, sonst die
Auswahl. Regeln rein/testbar in **`lib/gebiet.ts`**
(`istImGebietAuswahl`, `applyGebiet`, `kommuneZustandAuswahl`,
`toggleKommuneAuswahl`, `nurKommuneAuswahl`, `toggleGemeindeAuswahl`,
`materialisiereGebiet`, `gebietsKommunen`, `auswahlStand`,
`effektiveKommunen`, `linkAusserhalbGebiet`, `nachrueckerKommunen`,
`migriereHiddenZuGebiet`).

**Die Gebiets-Wahl führt direkt zu „nur eine Kommune" und zu „keine"**
(seit 2026-09-29; PostHog zeigte „alle abwählen" bis zu viermal am Stück je
Gruppe oder 20 Kommunen einzeln abgehakt). Jede Kachel trägt „nur diese"
(`nurKommuneAuswahl`: die ganze Kommune samt Mitgliedern wie
`toggleKommuneAuswahl` beim Anschalten; die übrige Auswahl fällt weg, auch
Einträge anderer Gebiete, weil das Gebiet exklusiv ist), sichtbar bei Hover,
Tastaturfokus und auf Touch immer. Der Chip „Keine" neben der Schnellauswahl
setzt die leere Auswahl. **Ein leeres Gebiet ist ein bewusster Zustand und
wird ausgesprochen, nie auf „alle" zurückgesetzt:** `auswahlStand` liefert
`nie-gewaehlt` / `leer` / `gewaehlt`, gemessen am AKTIVEN Gebiet (Reste einer
anderen Landkarte zählen als leer, denn Einstieg, Explorer und
Mandatsträgerliste stehen dann gleich leer da). Bei `leer` meldet die Fußzeile
das im Hinweiston statt „0 ausgewählt, gespeichert", und der Besuchssatz auf
Heute lässt seinen Zahlteil weg (`lib/besuch.ts`).

**`hiddenStaedte` bleibt als ALT-FELD im Profil stehen**, wird aber nur noch
GELESEN: `app/api/preferences/route.ts` migriert es beim Lesen (nicht beim
Schreiben — wer die App nach der Umstellung nie öffnet, behält sein
Alt-Profil unangetastet), und `savePreferences` erhält es aus dem Bestand,
damit ein Rollback ein intaktes Alt-Profil vorfindet.

**Zwei Sorten Einträge** wie zuvor: blanke Top-Facetten (`"Melle"`,
`"Samtgemeinde Fürstenau"`) meinen die ganze Kommune, `gemeinde:`-präfixierte
(`"gemeinde:Gemeinde Berge"`) nur eine Mitgliedsgemeinde. **Das Präfix ist nicht
Kosmetik:** Die Samtgemeinde-EBENE heißt in den Daten genauso wie die
Samtgemeinde als Ganzes: „Samtgemeinde Fürstenau" ist Top-Facette *und*
Mitglieds-Facette (für die Dokumente der SG-Verwaltung). In einem
gemeinsamen Namensraum verlöre man mit den Verwaltungs-Dokumenten die ganze
Samtgemeinde. Das Präfix und `parsePreferences` liegen weiter in
`lib/preferences.ts`; die Oberfläche (`app/gebiet/gebiet-client.tsx`) rechnet
die neue Menge aus und übergibt sie an `setzeGebiet` in der App-Schale — die
Schale kennt die Samtgemeinde-Regeln bewusst nicht. Die PUTs sammeln sich
dort in einem 600-ms-Fenster; ein Regions-Klick setzt ein Dutzend Häkchen
und löste sonst ein Dutzend Bucket-Schreibvorgänge aus.

**Seit 2026-08-11 ist „Mein Gebiet" ein bildschirmfüllendes MODAL**
(`app/components/GebietModal.tsx`), kein Seitenwechsel mehr. Alle vier
Einstiege — „ändern" auf Heute, das Band „noch kein Gebiet gewählt", das
Auge am Kommune-Filter und die Zeile „Gebiet: N Kommunen" im Explorer —
rufen `oeffneGebiet(quelle)` aus der App-Schale. Drei Punkte, die nicht aus
dem Code folgen:
1. **Bewusst KEINE Intercepting-Route** wie bei `/person/<id>`. Ein
   Intercepting-Modal ist trotz Overlay eine echte Navigation: RSC-Request,
   neuer `pathname` (daran hängen `istAktiv` und `zeigtKopfleiste`), neuer
   History-Eintrag. Der Explorer verliert dabei Scrollposition und
   Client-Cache — genau das, was der Commit `perf(explorer)` gerade erst
   teuer erkauft hat.
2. **Die Seite `/gebiet` bleibt** (Lesezeichen, geteilte Links, Proxy-Matcher)
   und rendert denselben `GebietClient`. Die optionale Prop `modal` schaltet
   die drei Unterschiede: Id auf der Überschrift für `aria-labelledby`,
   Fußknopf „Fertig" statt „Zum Einstieg" und `<div>` statt `<main>` (zwei
   `main`-Landmarken in einem Dokument sind ein a11y-Fehler).
3. **Die Aggregate holt das Modal EINMAL** über `/api/gebiet-daten`
   (`lib/gebiet-daten-server.ts` hält den TTL-Cache, den sich Route und
   Seite teilen — die beiden ~6-MB-Indexe werden nicht doppelt ausgewertet;
   `lib/gebiet-daten.ts` hält die client-sicheren reinen Teile). Der Tag
   gehört in den Cache-Schlüssel: über Mitternacht verschiebt sich das
   12-Monats-Fenster.
   Weil ein Neurechnen beide Indexe (inzwischen über 30 MB) aus GCS lädt und
   auf einer kalten Instanz bis zu 10 s kostet, wartet darauf niemand mehr:
   die Route ist `force-static` mit `revalidate = 300` (kommt aus dem CDN,
   wie die Explorer-Teile), die App-Schale lädt im Leerlauf vor
   (`lib/gebiet-daten-laden.ts`, Vorladen und Öffnen teilen sich den Abruf),
   und der Server liefert nach Ablauf der Frist den Stand von vorhin und
   rechnet im Hintergrund nach. Nur über Mitternacht wird gewartet.

**„Mein Gebiet" ist seit 2026-10-12 Karte und Liste, verbunden** (Code `app/components/gebiet/`,
Logik in `lib/karten.ts`, `lib/gebiet-suche.ts`, `lib/karte-ansicht.ts`,
`lib/karte-labels.ts`). Links die Liste, rechts die Umrisskarte, oben rechts eine
kleine Übersichtskarte Nordwestdeutschland als Gebiets-Umschalter (ersetzt die
Reiter von 2026-08-24). Die Auswahl selbst läuft unverändert über `lib/gebiet.ts`
und `setzeGebiet`/`setzeRegion`. Acht Punkte, die man dem Code nicht ansieht:
1. **Die Geometrie ist statisch, die Wählbarkeit kommt aus dem Bestand.**
   `public/karten/<gebiet>.json` sind vorprojizierte SVG-Pfade aus BKG VG250
   (Neubau `scripts/karten/bauen.sh`, Quellenvermerk an jeder Karte Pflicht).
   `verbindeKarte` legt sie auf `GebietsDaten.kommunen`: eine Fläche ohne Kommune im
   Index ist nicht anklickbar, ein Mitglied, das die Daten nicht führen, ist grau
   und vorschlagbar. Umgekehrt bleibt ein Mitglied des Bestands ohne Fläche
   wählbar, als Schalter in der Kartenleiste beim Hineinzoomen (`FERNE_MITGLIEDER`
   in `scripts/karten/02_zuordnung.py`, heute leer). Die Mitglieder einer Samtgemeinde stehen in
   `filter-sort.SAMTGEMEINDEN` vollständig, auch ohne eigene Vorlagen (Ankum hat
   nur Sitzungen, Kettenkamp noch nichts), sonst stünden sie hier als „nicht
   erfasst", obwohl ihr Portal längst gelesen wird. Eine neu erfasste Kommune
   erscheint in der Liste sofort, auf der Karte erst nach dem Neubau (`ohneFlaeche`);
   `lib/karten-dateien.test.ts` macht den Build rot, sobald `regionen.ts` eine
   Kommune ohne Fläche führt.
2. **Die Kreisebene ist nie Klickfläche.** Der Kreistag deckt geografisch alle
   Gemeinden des Kreises ab; er ist oberste Listenzeile und Schalter in der
   Kartenleiste, gewählt zeigt ihn ein Doppelrand. Ebenso hat die
   Verwaltungsebene einer Samtgemeinde keine Fläche, sie wird beim Hineinzoomen
   zum Schalter.
3. **Ohne Aufschlüsselung im Bestand keine Mitgliedsflächen** (`MIN_MITGLIEDER`):
   dann wählt man die Einheit nur als Ganzes, sonst stünden Schalter ohne Wirkung da.
4. **Der Gebietswechsel fragt erst, dann gibt es Rückgängig.** Die Frage steht
   inline am Umschalter (`alertdialog`, kein Dialog im Dialog) und nennt die
   Auswahl, die verloren geht. Rückgängig ruft `setzeRegion(alt)` und danach
   `setzeGebiet(alteAuswahl)`, beide landen im selben 600-ms-Speicherfenster.
   Ein geplantes Gebiet bleibt Vorschau (`RegionPlatzhalterListe`).
5. **Vorschlagen geht auf der Karte:** jede graue Fläche (Nachbarkreise samt
   NRW, nur über die Kreisebene erfasste Gemeinden, nicht erfasste Mitglieder)
   und jede Zeile „Nicht erfasst in der Nähe" öffnet `KommuneVorschlagDialog`,
   ein eigenes `Popover` über dem Fenster (Escape-Stapel), gesendet an dieselbe
   `/api/kommune-wunsch` wie die Leiste. „Vorgeschlagen" merkt sich nur der
   Browser (localStorage), eine Zählung je Kommune gibt es bewusst nicht.
6. **Esc geht schrittweise zurück:** Suche leeren, Zoom verlassen, Wechselfrage
   schließen, erst dann das Fenster. Wer im Fenster ein neues Esc-Ziel baut,
   stoppt das Ereignis mit `stopImmediatePropagation`, sonst schließt
   `Popover` (Listener auf `document`) gleich mit.
7. **Das Gebiet `sh` heißt „Nordfriesland"** (`GEBIETS_LABEL`), denn es ist nur
   der Kreis; auf der Karte daneben liegen Steinburg und Pinneberg, ebenfalls
   Schleswig-Holstein. Der Schlüssel `sh` steht in gespeicherten Profilen und bleibt.
   Ebenso heißt `osnabrueck` „Landkreis Osnabrück", die Stadt ist nicht erfasst.
   Die Klickfläche eines Gebiets auf der Übersichtskarte ist sein ganzer Kreis
   (`hit`), sichtbar gefärbt sind nur die erfassten Kommunen.
8. **Die Ansicht startet mit der Liste und hängt am Konto** (seit 2026-10-13,
   `lib/gebiet-ansicht.ts`, Profilfeld `gebietAnsicht`): Liste (mit kleiner Karte
   daneben), Karte und Liste, oder nur Karte. Wer umschaltet, findet seine Wahl auf
   jedem Gerät wieder; vorher lag sie nur im Browser.
Die Heute-Frage „In welchem Gebiet arbeitest du?" zeigt dieselbe Übersichtskarte
neben den Knöpfen; ihr Feld hat eine feste Form, damit das Band nicht springt,
wenn die Datei ankommt.

**„Seit wann wird das eigentlich erfasst?" wird ABGELEITET, nicht gepflegt**
(seit 2026-08-26, `lib/erfassungszeitraum.ts`, Zeile `.geb-zeitraum` unter
den Gebiets-Reitern). Die Kacheln zeigten Dokumentzahlen, aber nirgends
stand, über welchen Zeitraum die entstanden sind, und mit einem
Archiv-Backfill bekommt EINE Kommune einen Bestand, der viermal so weit
zurückreicht wie der des ganzen Gebiets. Fünf Punkte, die man dem Code nicht
ansieht:
1. **Keine Tabelle mit Startdaten.** Die wäre beim nächsten Kommunen-Ausbau
   still veraltet, dieselbe Haltung wie bei `gebietsReiter` („erfasst" oder
   „geplant" entscheiden die Daten). `erfassungProKommune` rechnet den
   Startmonat je Kommune serverseitig aus beiden Indexen; er reist als
   `GebietsDaten.erfassung` mit (rund 40 kurze Strings, nicht der 6-MB-Index).
2. **Gezählt werden nur Monate mit mindestens drei Einträgen.** Im
   Sitzungs-Index stehen vereinzelt Alt-Sitzungen (Melle führt eine aus
   12/2023), die über eine Nachpflege hereinkamen. Sie sind erfasst, aber
   sie sind kein Erfassungs-BEGINN.
3. **Sitzungen zählen mit**, sonst fehlte eine Kommune, die Sitzungen, aber
   keine einzige Vorlage liefert; deswegen wirft schon
   `gebiet-daten-server.ts` beide Indexe zusammen.
4. **Das Gebiet nennt den MITTLEREN Startmonat seiner Kommunen**, nicht den
   frühesten und nicht den spätesten: den frühesten bewegte eine Kommune mit
   Archiv, den spätesten eine, deren RIS im ersten Fenster nichts
   veröffentlicht hat.
5. **Die Ausnahme steht daneben, statt im Mittel zu verschwinden.** Eine
   Kommune, die mindestens `ARCHIV_ABSTAND_MONATE` (12) weiter zurückreicht,
   wird eigens genannt („Ausnahme: <Kommune> reicht zurück bis März 2019").
   Zwölf Monate, weil die normale Streuung ein bis vier Monate beträgt und
   ein Archiv-Backfill Jahre. Heute ist die Zeile deshalb still; sie
   erscheint von selbst, sobald der Backfill im Index steht — es gibt nichts
   nachzuziehen. Tests: `lib/erfassungszeitraum.test.ts`.

**Das Gebiet gilt HART**, nicht nur als Voreinstellung: Heute-Feed,
Explorer (Grundmenge, damit auch die Volltext-Treffer), Mandatsträger-Liste
und Themen-Liste. **Ausnahme mit Absicht:** trägt die URL einen
`stadt`-Parameter mit einer Kommune außerhalb des Gebiets, GEWINNT der Link
(der Empfänger soll sehen, was der Absender sah) und der Explorer blendet
einen Hinweis samt „auf mein Gebiet zurücksetzen" ein. Führt der Link in ein
fremdes GEBIET (Punkt 5 oben), gilt die eigene Auswahl dort gar nicht.

**Namensraum-Falle:** Personen-Index und Themen-Register führen Kommunen als
reine NAMEN (`"Gemeinde Berge"`), das Gebiet als Facetten (`"Samtgemeinde
Fürstenau"`). Jeder Name muss deshalb durch `stadtFacetForName` /
`memberFacetForName` (**`lib/filter-sort.ts`**). Ohne diesen Schritt filtert
das Gebiet dort still ins Leere, ohne jede Fehlermeldung.
