# Datenabdeckung prüfen

Ziel ist die bestmögliche Abdeckung dessen, was jedes RIS hergibt. Die typische Lücke wirft nichts: der Lauf endet grün, und erst eine **Quote** je Kommune verrät sie („0 von 24 Bürgermeistern", „33 von 46 ohne Fraktion"). Gefunden wird sie deshalb nur, indem man je Kommune gegen **Invarianten** misst, also gegen Aussagen, die für jede Kommune gelten müssen, solange die Quelle nichts anderes belegt.
Welche Portale ab Werk eingetragen sind, steht in [kommunen.md](kommunen.md) §1; Befunde zu OParl, regisafe und ALLRIS net gelten für die jeweilige RIS-Familie.

**Automatisch** misst `abdeckung.py` nach jedem wöchentlichen Personen-Lauf die Invarianten unter „Gremien" und „Personen" und mailt, was seit dem letzten Lauf neu bricht (`docs/alarme.md`, „Abdeckungs-Wächter"). Die Mail ist der Einstieg in Schritt 2. Ein Befund, der schon vor dem ersten Lauf bestand, meldet der Wächter nie; den ganzen Befundstand zeigt nur der Handlauf. Fällt Rat oder Spitzenamt NEU weg, hält der Lauf die Kommune schon vor dem Write auf ihrem alten Stand und mailt „alter Stand gehalten" (`docs/alarme.md`, „Abdeckungs-Halt"); der Handlauf zeigt dann den gehaltenen Stand, die frischen Befunde stehen in Mail und Log.

**Vor dem Deploy** hält `test_korpus` jeden echten Gremiennamen und jede echte Rolle gegen `classify_art`, `aemter.amt` und `aemter.amt_aus_name`: eine Parser-Änderung, die an einer anderen Kommune bricht, wird dort rot. Ist die geänderte Einordnung gewollt, `./.venv/bin/python korpus.py --update` und den Diff von `tests/fixtures/korpus.json` mitcommitten; er zeigt jede betroffene Kommune.

**Wann von Hand:** nach jeder Änderung an Adapter, Parser, `scrape_stammdaten`, `aemter`, `person_merge` oder `s3personen`/`s3gremien`; nach dem Lauf, der sie ausliefert; bei Redaktions-Feedback zu einer falschen oder fehlenden Angabe; nach jeder neuen Kommune (`docs/kommune-einbauen.md` Schritt 9).

## Ablauf

1. **Messen, über alle Kommunen.** `./.venv/bin/python abdeckung.py` für die Invarianten (rund 2,5 min, liest die öffentlichen Artefakte, `!` markiert eine Kommune mit Befund), `./.venv/bin/python paritaet.py` für die Merkmale. Jede Zahl je Kommune, nie summiert; eine Summe versteckt den Ausreißer. Verdächtig ist jede gebrochene Invariante und jede Quote, die deutlich unter den **Geschwistern** liegt (Kommunen derselben Familie).
   **Fertig, wenn:** für jede Kommune jede Invariante gemessen ist und die Verdachtsfälle als Liste vorliegen.

2. **An der Quelle nachsehen.** Live und nur lesend die Rohseite des Verdachtsfalls öffnen und die Angabe suchen. Eine Familie ist nicht homogen: dieselbe Angabe steht je Portal an einer anderen Stelle (Beispiele im Katalog). Die Rohseite wird die Test-Fixture.
   **Fertig, wenn:** feststeht, ob die Quelle die Angabe führt und wo.

3. **Einordnen.** Führt die Quelle sie: Erfassungslücke, per TDD fixen, an der Stelle, wo die Daten entstehen (Adapter bzw. `aemter`/`scrape_stammdaten`, nie in einer Ansicht). Führt sie sie nicht: Quellengrenze, mit Beleg in `paritaet.QUELLENGRENZEN` (bzw. `abdeckung.DOPPELSPITZEN`) und im Themen-Doc („Portal X veröffentlicht keine Funktion").
   **Fertig, wenn:** jeder Verdachtsfall Lücke mit Test oder belegte Grenze ist.

4. **Über alle Familien nachziehen.** Ein Befund ist eine Frage an alle Familien und alle Portale, nicht nur an die gemeldete Kommune: eine falsch gelesene Mitgliedschafts-Historie führte zur Prüfung aller Familien, ein Amt im Namen zu rubin, regisafe und SessionNet. Jede Familie live nachsehen, auch die „unauffälligen".
   **Fertig, wenn:** für jede Familie steht, ob sie betroffen ist, mit Beleg.

5. **Nach dem Lauf erneut messen.** Deploy, den betroffenen Job laufen lassen (Personen: `ratsmonitor-personen`), dann Schritt 1 wiederholen. Erst der Live-Stand zeigt, ob der Fix trägt: nummerierte Gemeindevertretungen eines Amtsportals fielen erst in der Messung nach dem Lauf auf, obwohl alle Tests grün waren.
   **Fertig, wenn:** die Quote der gefixten Kommunen gestiegen ist und keine andere Kommune gefallen ist.

6. **Dokumentieren.** Befund, Quelle, Zahlen vorher/nachher ins Themen-Doc (`docs/personen-gremien.md`, `docs/sitzungen-termine.md` …), neue Portal-Eigenheit nach `docs/adapter-eigenheiten.md`, neue Invariante in den Katalog unten und, wo messbar, per TDD in `abdeckung.befunde`.

## Invarianten-Katalog

Automatisch gemessen (`abdeckung.py`): alle unter „Gremien" und „Personen" außer „Fraktionen sind als Fraktion erkannt" und Platzhalter-Namen; die zeigen sich nur indirekt (Fraktionsquote) bzw. sind aus den Profilen schon gefiltert. Ein gesperrtes Portal (`data/portal-sperre.json`) misst der Wächter nicht, es behält seinen Stand. Woher eine Invariante kam und welche Nachbesserung sie auslöste: `docs/nachjustierungen.md`.

### Gremien

- **Jede Kommune hat einen Rat** (`art == "Rat"`). Räte heißen je Land und Portal anders: Gemeindevertretung, Stadtvertretung, Stadtverordnetenversammlung, Ratsversammlung, Kreistag, nummeriert („02 - Gemeindevertretung X"). Fehlt der Rat, fehlen auch alle Ämter, die `scrape_stammdaten.amt_zu_gremium` an ihn hängt. Zuständig: `classify_art`.
- **Ratsmitglied ist, wer ein Mandat hat.** „Verwaltung", „Teilnehmer der Verwaltung" (Wangerland), Gäste und Protokollführung stehen in manchen Portalen in der Ratsliste; `abdeckung._mit_mandat` zählt sie nicht, ein Spitzenamt daneben schon („Verwaltung, Samtgemeindebürgermeister").
- **Die Ratsgröße ist plausibel** (gegen die gesetzliche Größe bzw. die Geschwister). Zu viele heißt meist: beendete Mitgliedschaften als laufend gelesen.
- **Fraktionen sind als Fraktion erkannt**, auch ohne das Wort: OParl über `organizationType`, die übrigen Familien über `store.fraktionen_aus_rollen`.

### Personen

- **Genau ein Spitzenamt je Kommune** (Bürgermeister, Oberbürgermeister, Samtgemeindebürgermeister, Landrat; `aemter_je_kommune` Rang 1). Null heißt fast immer: das Amt steht woanders. Bekannte Stellen: Namenspräfix, Feld `Titel` (rubin), Personenliste `is-mayor-data` bzw. Präfixzeile (regisafe), Spalte „Mitgliedschaft" (SessionNet Belm), Rolle (OParl). Mehr als eins heißt: alte Perioden oder Verbandsversammlung mitgezählt. Belegte Grenze: in Schleswig-Holstein sitzt der hauptamtliche Bürgermeister oft in keinem Gremium.
- **Jedes laufende Ratsmitglied hat eine Fraktion** oder ist ausdrücklich fraktionslos. Führt nur ein Teil der Räte eines Slugs keine Fraktionen (etwa kleine Inselgemeinden eines Amts), gehört der Beleg je Rat nach `abdeckung.RAETE_OHNE_FRAKTION`, nicht slugweit nach `paritaet.QUELLENGRENZEN`. Viele ohne heißt: Ende in der Zukunft als beendet gelesen (`store.laufend_am` bzw. `sql_laufend` gilt überall, nie `bis IS NULL`), Fraktion ohne das Wort, oder Zeilen ohne Gremium-Link verworfen (älteres ALLRIS-classic-Layout).
- **Höchstens ein Fraktionsvorsitz je Fraktion**, außer die Quelle führt eine Doppelspitze (belegt etwa bei lkos).
- **Namen sind Namen.** Kein Platzhalter (N.N., Ziffer am Wort wie „Fachbereich1", Rollen wie „Elternvertreter/innen"; `person_merge.ist_platzhalter`), kein Amt im Namen (`aemter.amt_aus_name`), kein „Nachname, Vorname", kein Komma-Tausch mitten in einem Vereinsnamen, keine Einrichtung im Namen („Anna Weber Deich- und Sielverband", „Grundschule am Markt") und keine Ziffer am Namensanfang („1. Vorsitzender GSB Bernd Albers"). Die Messung ist bewusst lockerer als der Filter `ist_platzhalter`, damit sie die nächste unbekannte Form meldet.
- **Eine Person, ein Profil.** Gleicher Name mit gleicher Partei-Wurzel in verschachtelten Kommunen (`person_merge.LIEGT_IN`: Kreis ⊃ Gemeinde, Samtgemeinde ⊃ Mitgliedsgemeinde) ist ein Profil; in Nachbargemeinden sind es zwei Menschen. Eine neue Kommune steht in `LIEGT_IN` oder in `person_merge.OHNE_KREIS` (ein Test erzwingt das); ohne Eintrag sieht auch der Wächter die Dublette nicht.
- **Ein Mensch, ein Wohnort.** Ein laufendes Ratsmandat in zwei Kommunen, die nicht ineinander liegen (`abdeckung.rat_doppelt`), heißt: der Merge hat zwei Menschen verschmolzen (gleichnamige Menschen aus zwei Ämtern) oder ein Amts-Split hängt Personal an jede Gemeindevertretung.

### Vorlagen und Sitzungen

Merkmale je Kommune misst `paritaet.py`; Monatsverteilung und Vorlagenarten stehen in `docs/kommune-einbauen.md` Schritt 7. Dort gilt dieselbe Regel: ein Sprung in der Verteilung oder eine Null gegenüber den Geschwistern ist ein Verdachtsfall für Schritt 2.
