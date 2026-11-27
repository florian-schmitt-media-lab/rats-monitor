# Index und GCS: Konsistenz, Nebenläufigkeit, Zeit-Split

Betrifft `data/explorer.json`, `data/sitzungen.json`, `data/gremien.json` und die Sidecars.
Key-Schemata stehen in [gcs-layout.md](gcs-layout.md).

### Index-Konsistenz: Sidecars sind die Wahrheit, geheilt wird nachts (seit 2026-08-05)
`data/explorer.json` wurde bisher NUR inkrementell gepflegt (`s3index.merge_new` im stündlichen Lauf) und hatte keinen Heilungspfad: ging ein Pass-Rückgabewert verloren (Wurf nach dem ersten Upload), lag das PDF in GCS, fehlte aber im Index — und weil `build_fulltext_db` seine **Vorlagen**-Dokumente aus `explorer.json` zieht, fehlte es damit auch in der Volltextsuche.
Also nie „in der Suche, aber nicht im Explorer" (das ist strukturell unmöglich), sondern **still komplett unsichtbar**. Autoritativ sind die Sidecars `<slug>/meta/<source_id>.json`: sie entstehen im selben Schritt wie das PDF. `s3index.audit/repair` gleicht beides ab, `build_s3_index.py` ist das CLI dazu (`--check` = nur prüfen, Exit 1 bei Drift), und der **nächtliche Rebuild-Job ruft die Heilung vor dem Volltext-Bau** (`build_fulltext_db._repair_index`) → Drift lebt maximal 24 h und wird geschlossen, bevor die FTS-DB daraus gebaut wird.
Drei Regeln, die nicht aus dem Code zu erraten sind: (1) **additiv, nie ersetzend** — Alt-Sidecars sind ärmer als der Index (leere `dokumente`/`beratungen`, Alt-Layout-Key, teils noch `s3://`-URLs aus der AWS-Ära); ein ersetzender Rebuild löschte Anlagen-Links und damit die Anlagen aus der Volltextsuche.
(2) **Waisen (PDF ohne Sidecar) werden nur gemeldet, nicht geheilt** — es gibt keine Metadaten dafür; sonst schriebe der Nachtlauf ewig denselben Index.
(3) **Zuordnung über den Ordner-Stamm**, nicht den Key: Alt-Layout (`<stem>.pdf`) und neues Layout (`<stem>/00_vorlage.pdf`) liegen nebeneinander im Bucket, ein Key-Vergleich meldete ~229 Fehlalarme.
Der Vollbau aus der **lokalen SQLite-DB** ist ersatzlos raus: die DB wird nur bei lokalen Läufen gefüllt (der Cloud-Job schreibt keine), ein Lauf hätte den Produktions-Index von 3.941 auf 2.507 Einträge zusammengestrichen.
Messung 2026-08-05: 3.940 Sidecars = 3.940 Index-Einträge, 0 Waisen, 0 unterverlinkte Einträge, 1 unverwertbares Legacy-Sidecar (Alt-Scraper ohne `id`/`slug`, die Vorlage selbst steckt unter ihrer OParl-Id im Index). Tests: `test_s3index_audit.py`.

### Der Index leitet ab, was vom Terminstand abhängt (seit 2026-09-17)

`s3index._beratungen_for_index` projiziert nicht nur, es **ordnet** die Beratungsfolge, wenn die Quelle keine Reihenfolge mitliefert (Erkennungsmerkmal: der Join-Schlüssel `_consultation`, den nur `adapter_oparl.paper_to_record` schreibt). Die Regel selbst steht in `beratungsfolge.ordne_ohne_quellordnung`; hier steht, **warum am Index und nicht im Sidecar**:

- Die Ordnung hängt am **Terminstand**, und der wächst weiter: cc-eGov kennt den Termin einer Station erst nach der Nachbereitung, der Kalender-Weg trägt ihn nachts nach. Eine Ordnung, die beim Erfassen ins Sidecar geschrieben würde, wäre schon veraltet, sobald der erste Termin dazukommt — und das Sidecar ist die Wahrheit, keine Ableitung.
- Am Index läuft **jeder Speiseweg** vorbei: `to_index_record` beim Rebuild und `patch_beratungen` bei jedem Termin- oder Ergebnis-Nachtrag. Die Ordnung entsteht damit jedes Mal aus dem neuesten Stand.
- Dasselbe Muster wie `doktypen.refine_vorlagenart` an derselben Stelle. **Mit demselben Vorbehalt:** der nächtliche Merge ist additiv und fasst Bestandseinträge nicht an, eine geänderte Ordnungsregel erreicht den Altbestand also nie von selbst. Tage nach Einführung der Regel standen deshalb noch über tausend Vorlagen in roher OParl-Reihenfolge. **Wer `beratungsfolge.ordne_ohne_quellordnung` ändert, fährt danach `repair_beratungsfolge_ordnung.py`** (erst `--dry-run`, ~40 s lokal). Es ordnet über `s3index.ordne_bestand` nur Einträge um, deren Stationen exakt denen des Sidecars entsprechen (reine Permutation, per `_cas`); ein zweiter Lauf meldet 0. Der Weg über `build_s3_index.py --force` ginge auch, baut aber alle Felder aller Kommunen neu.
- Das Frontend sortiert weiterhin (`frontend/lib/beratungsfolge.ts`), ist auf einer so geordneten Kette aber ein **Fixpunkt** — beidseitig durch einen Test festgehalten. Es bleibt als Netz für Alt-Indexe stehen.

### Die drei Indexe schreiben mit Precondition, und geschützt wird der MERGE, nicht der Write (seit 2026-08-24)
`data/explorer.json`, `data/sitzungen.json` und `data/gremien.json` wurden von jedem Schreiber unbedingt überschrieben.
Zwei Schreiber gibt es dort regelmäßig: der stündliche Cloud-Run-Job und ein lokaler Lauf (Backfill, Einmal-Reparatur, zweite Claude-Session). Wer als Zweiter schrieb, machte die Änderung des Ersten still rückgängig — ohne Fehler, ohne Log, ohne Spur; am 2026-08-24 hat es einen Reparaturlauf getroffen.
`s3util.cas_update` ist der gemeinsame Weg (Muster `build_summaries._write_entry`), die drei Module rufen ihn über ein modul-eigenes `_cas`. Sechs Dinge, die man dem Code sonst nicht ansieht:
1. **`if_generation_match` allein in `write_index` hätte nichts repariert.**
   `write_index` kennt den Merge nicht — die Precondition macht aus dem stillen Lost Update nur ein `PreconditionFailed`, und `merge_new` fängt das eine Zeile weiter mit `except Exception` wieder weg.
   Der Retry muss **load → merge → write** umschließen, sonst ist die Änderung genauso verloren, nur mit mehr Code davor.
2. **`write_index` bleibt mit Absicht unbedingt.**
   Es ist der Vollbau-Weg (Bestand von Grund auf neu erzeugt); dort gibt es nichts zu mergen.
   Wer einen GELESENEN Stand verändert, nimmt `_cas` — das steht als Warnung in allen drei Docstrings, weil der Unterschied dem Aufruf nicht anzusehen ist.
3. **Der mutator muss wiederholbar sein.** Bei einem Konflikt läuft er ein zweites Mal auf dem frischen Stand. Ein Zähler ausserhalb (`added`, `getroffen`) zählt sonst doppelt — deshalb setzt jeder mutator ihn in der ersten Zeile zurück.
4. **Backoff mit Jitter, und die Zahlen sind gemessen.**
   Die Abnahme lief gegen echtes GCS: drei Prozesse, je 12 Runden auf denselben Key.
   Ohne Precondition kamen von 36 Einträgen 8 an (28 verloren). Mit Precondition, aber **ohne Pause**, verlor einer von drei Prozessen den Wettlauf komplett und starb nach 5 Versuchen — zwei Schreiber lesen gleich schnell neu und stossen im Gleichtakt wieder zusammen.
   Mit 8 Versuchen und exponentiellem Backoff plus Jitter: 36 von 36, alle drei Prozesse durch.
5. **`get_json` hatte dieselbe 404-Race wie `get_json_with_generation`** — und ungeschützt.
   Bei genau dieser Abnahme sind zwei von drei Prozessen daran gestorben: das Lesen holt erst das Blob (mit Generation) und lädt dann den Inhalt, ein fremder Schreiber dazwischen macht daraus eine **404 auf einen existierenden Key**. `load_index()` liest darüber.
   Jetzt trägt `get_json` denselben Retry.
6. **Kein Treffer heißt kein Schreiben.**
   Gibt der mutator `None` zurück, unterbleibt der Upload — der Index behält seine Generation und das Frontend seinen Cache (dieselbe Regel wie bisher schon bei `patch_beratungen`/`patch_termin`, jetzt am gemeinsamen Chokepoint).
Der Fake-Bucket für Tests liegt als `fake_gcs.py` im Repo-Root: er bildet Generationen nach und **prüft die Precondition wirklich**. Ein Fake ohne das lässt jeden CAS-Test grün werden, auch wenn der Schutz gar nicht greift — genau deshalb wurden die Mocks in `test_s3index_beratungen`/`test_sitzungstermin`/`test_s3sitzungen*` durch ihn ersetzt statt nachgezogen.
**Seit 2026-09-23 per CAS** (drei parallele Gruppen des Stundenlaufs): `data/leerlauf.json` und `data/captcha-alerts.json`; die Mutatoren fassen nur die eigenen Slugs an. **Nicht umgestellt** (bewusst, eigene Entscheidung): `data/ocr-docs.json`, die `pending_protocols`-Worklists und `build_gremien_index.main` (Vollbau aus der lokalen DB) — dort schreibt heute je ein Job, und der Vollbau aus der lokalen SQLite-DB hat ohnehin das größere Problem (s. „Index-Konsistenz" ganz oben in dieser Datei). Tests: `test_s3util_cas.py`, `test_index_lost_update.py`, `test_s3util_generation.py`.

### Der Protokoll-Index war der vierte, ungeschützte Schreiber (behoben 2026-09-16)

`data/protokoll-index.json` fiel bei der Precondition-Umstellung vom 2026-08-24 durch das
Raster: `protokollauszug.schreibe_index` schrieb das ganze Objekt **unbedingt** per
`put_bytes`. Das ist hier besonders gefährlich, weil `build_summaries.run` den Index zu
Lauf-**Beginn** lädt und am **Ende** zurückschreibt — bei einem `--rebuild-protokolle`
liegen dazwischen Stunden. Zwei überlappende Läufe machten sich damit spurlos rückgängig:
letzter Schreiber gewinnt, kein Fehler, kein Log, nur ein `gescannt`-Eintrag weniger.

Der Defekt war bis dahin fast harmlos, weil nur der stündliche Job schrieb. **Mit der
Aufteilung des Stundenlaufs am selben Tag hörte das auf**, eine Theorie zu sein: seitdem
schreibt der Nachlauf-Job den Index, und ein Hand-Lauf von `build_summaries` daneben
(Backfill, Rebuild) ist Alltag. Belegt wurde es noch am Tag des Umbaus — ein Nachlauf las
den Index um 15:06 und schrieb ihn um 15:08, während ein seit 14:28 laufender Rebuild ihn
danach komplett zurückschrieb; alles dazwischen Gescannte war weg.

Seitdem läuft `schreibe_index` über `s3util.cas_update`, in zwei Spielarten:

- **Additiv (Normalfall).** `_merge_index` legt fremden und eigenen Stand zusammen, je
  Schlüssel gewinnt der eigene — wer neu gescannt hat, hat den frischeren Stand, und was
  nur der andere kennt, bleibt. Der Mutator ist billig und wiederholbar, wie `cas_update`
  es verlangt; die teure Auswertung passiert vorher, nicht im Mutator.
- **Ersetzend (`ersetzend=True`, nur `--rebuild-protokolle`).** Der Rebuild **entfernt**
  veraltete Fundstellen; ein additiver Merge holte sie aus dem fremden Stand zurück, der
  Rebuild liefe durch, meldete Erfolg, und die Geister-Segmente stünden wieder da.
  Ersetzend heisst trotzdem nicht bedingungslos: auch dieser Weg läuft über `cas_update`
  und fällt nie in einen halben fremden Schreibvorgang. Ein Rebuild überschreibt aber, was
  ein paralleler Lauf beigetragen hat — **er sollte der einzige Schreiber sein**.

**Entfernend schreiben zwei Aufrufer, nicht einer** — das ist beim ersten Anlauf durchs
Raster gefallen und wurde beim Gegenlesen gefunden: neben `build_summaries --rebuild-protokolle`
auch `repair_protokollauszuege.reklassifizieren`. Dessen `index_bereinigen` streicht
Fundstellen mit toter Alt-URL und **löscht die Vorlage ganz** aus `fundstellen`, wenn danach
nichts übrig bleibt. Additiv gemerged kam genau dieser Schlüssel aus dem fremden Stand
zurück: das Werkzeug meldete „1 Eintrag gestrichen", und die tote Fundstelle stand wieder da.
Ein Teilfall funktionierte dabei sogar — wird eine Liste nur gekürzt statt geleert, gewinnt
der eigene Stand den Schlüssel und die Kürzung hält. Kaputt war nur das vollständige
Entfernen, also der Fall, der am seltensten auffällt. **Merksatz: wer aufräumt, schreibt
ersetzend.** Ein Werkzeug, das entfernt, darf sein Ergebnis nie additiv zurückschreiben.

Die verallgemeinerbare Regel dahinter, und der Grund, warum zwei Aufrufer denselben Fehler
machten: **ein additiver Merge kann ein vollständiges Löschen prinzipiell nie abbilden.** Er
kennt nur „vorhanden" und „nicht erwähnt", und beides liest er als „behalten" — ein gelöschter
Schlüssel ist von einem Schlüssel, den dieser Lauf nur nicht angefasst hat, nicht zu
unterscheiden. Deshalb hat **`ersetzend` bewusst keinen Default**: mit einem Default erbte
jeder neue Aufrufer den Fehler stillschweigend, und genau so ist er am 16.09. gleich zweimal
entstanden. Wer den Index schreibt, muss die Frage jetzt beantworten, sonst wirft der Aufruf
einen `TypeError` — eine rote Testsuite statt stiller Datenverlust.

Damit ein ersetzender Schreibvorgang nicht still bleibt, schreibt er eine Zeile ins Log
(`[protokoll-index] ERSETZENDER Schreibvorgang: … — paralleler Beitrag geht dabei verloren`).
Wer später eine verschwundene Fundstelle sucht, kann sie damit zuordnen, statt sie für einen
Geist zu halten.

Selbstheilend war der alte Zustand übrigens schon: verlorene `gescannt`-Einträge lässt der
nächste Lauf erneut auswerten. Er kostete nur jedes Mal die Arbeit doppelt — und das sieht
man einem grünen Lauf nicht an. Tests: `test_protokoll_index_cas.py`.

### Der Explorer liefert sechs Monate, das Archiv kommt auf Zuruf (seit 2026-08-26, Fenster halbiert 2026-09-16)
`data/explorer.json` ging komplett als RSC-Payload an jeden Besucher von `/explorer` — gemessen 10,2 MB bei 7.105 Vorlagen, dazu 5,1 MB `sitzungen.json`. (Seit 2026-09-23 kommen beide Fenster als Teile je Gebiet über `/api/explorer-aktuell/[gebiet]/[teil]` bzw. `/api/explorer-archiv/[gebiet]/[teil]`, s. `frontend/docs/daten-und-caching.md`.) Ein Archiv-Backfill legt Tausende Vorlagen obendrauf, Megabytes für einen Bestand, den im Alltag fast niemand aufruft.
`s3split.py` schreibt deshalb daneben eine geteilte Fassung.
Sechs Dinge, die man dem Code sonst nicht ansieht:
1. **Es ist eine ABLEITUNG, kein Umzug.**
   `explorer.json` und `sitzungen.json` bleiben unverändert die eine Wahrheit.
   Daran hängen rund zwei Dutzend Leser — `build_fulltext_db` (die Volltextsuche deckt den GANZEN Bestand ab), `s3index.audit/repair`, `build_summaries`, `build_beschluss_status`, `build_entities`, `abo_korpus`, `analytics_rollup`, `paritaet`, `leerlauf --messen`, die Vorlagen- und Sitzungs-Detailseiten, `gebiet-daten`, `kommunen-zahl`, `portal-namen`. Ein physischer Split müsste sie alle mitnehmen und machte jeden vergessenen Leser **still** blind.
   Eine Ableitung kann das nicht: wer sie nicht kennt, liest weiter die volle Datei.
2. **Der Grenzmonat liegt in BEIDEN Dateien.**
   Rollt der Schnitt zum Monatswechsel weiter, kann ein Client die neue Aktuell-Datei (ohne den alten Grenzmonat) neben einer noch gecachten alten Archiv-Datei sehen.
   Nur durch die Überlappung fehlt der Monat in keiner Kombination.
   Gegenprobe für die andere Richtung: dort entsteht ein Duplikat, und das entfernt `mergeNachId` per `id` — der aktuelle Stand gewinnt, er ist der frischere.
3. **Ohne Datum heißt aktuell.** Ein Eintrag ohne `freigabedatum`/`sitzungsdatum` wäre im Archiv unsichtbar, solange niemand den Zeitraum aufzieht. Dieselbe Haltung wie bei `s3gremien.aufgeloest`: im Zweifel zeigen, nicht verstecken.
4. **Die Ableitung braucht kein CAS**, obwohl der Voll-Index eins hat: sie ist eine reine Funktion des soeben geschriebenen Standes.
   Verliert ein Schreiber das Rennen, wiederholt `cas_update` seinen Merge und er leitet danach ab. Schlimmstenfalls hinkt sie eine Stunde hinterher.
5. **Der Nachtlauf erneuert sie UNBEDINGT.** Hinge sie nur an `merge_new`, wanderte die rollierende Grenze in einer stillen Woche nie — der Explorer zeigte weiter einen Monat, der längst ins Archiv gehört.
6. **Eine Volltextsuche lädt das Archiv IMMER nach.**
   Die FTS-DB deckt den ganzen Bestand ab; ohne die Archiv-Daten fände ein Treffer auf eine Vorlage von 2022 im Explorer keine Karte und fiele **still** aus der Trefferliste.
   Ein stilles „keine Treffer" wäre schlimmer als ein Download.
   Fehlt die geteilte Fassung ganz (halber Rollout, Pipeline zurückgerollt), liefert `deuteAktuell` `null`, das Frontend nimmt den vollen Index und verhält sich exakt wie vorher.
   Tests: `test_s3split.py`, `test_s3split_hooks.py`, `frontend/lib/explorer-archiv.test.ts`.

### Die Historie ist die Wahrheit, die Besetzung ihre Ableitung (seit 2026-09-16)
Zwei neue Artefakte, zwei verschiedene Schreibweisen — und der Unterschied ist derselbe wie zwischen `explorer.json` und `explorer-aktuell.json`:
- `data/mitgliedschafts-historie.json` wird **per CAS** gemergt (`mitgliedschafts_historie.merge_nach_gcs`). Zwei Schreiber fassen es an, der Wochenjob und ein lokaler Lauf, und der Inhalt ist nicht reproduzierbar: er ist die aufgelaufene Beobachtung vieler Läufe. Ein Lost Update wäre eine Woche Beobachtung, die niemand zurückholt. Der Mutator ist deshalb eine **pure Funktion** (`merge(alt, snapshot, run_ts)`) — bei einem Konflikt läuft er ein zweites Mal auf frischem Stand, `test_mitgliedschafts_historie.test_derselbe_lauf_zweimal_gemergt_aendert_nichts` hält das fest.
- `data/gremien-historie/<slug>.json` wird **unbedingt** geschrieben (`gremien_besetzung.schreibe`). Es ist eine reine Funktion des soeben gemergten Standes und jederzeit reproduzierbar; ein paralleler Schreiber hat hier nichts beizutragen. Einzelfehler werden bewusst NICHT gefangen: 1.317 von 1.318 still geschriebene Dateien wären schlimmer als ein sichtbar gescheiterter Lauf.
Die Reihenfolge im Job ist tragend: Leer-Wächter → Journal (CAS) → Besetzung (Ableitung) → `gremien.json` → Profile → Ping. Ein Wurf an irgendeiner Stelle hält den Ping zurück und löst den Deadman aus (`test_personen_all_historie.py`).
