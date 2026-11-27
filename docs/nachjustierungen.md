# Nachjustierungen auswerten

Jeder `fix`-Commit belegt einen Fehler, den nichts automatisch gemeldet hat. Die Frage je Fix: **Welche Prüfung hätte ihn sofort gemeldet**, und gilt sie für jede Kommune und jede RIS-Familie? Ziel ist, dass dieselbe Fehlerklasse beim nächsten Mal von selbst auftaucht: vor dem Deploy rot, nach dem Lauf per Mail, und wo beides nicht geht, zumindest als Befund im Handlauf.

**Wann:** wöchentlich und nach jedem Tag mit mehreren Fixes am selben Thema. Die Kandidaten liefert

    ./.venv/bin/python nachjustierungen.py            # offene fix-Commits der letzten 7 Tage
    ./.venv/bin/python nachjustierungen.py --seit 2026-09-29 --alle

Es zeigt je Fix die Commits, die die geänderten Zeilen gebaut haben (`git blame`), mit Abstand in Stunden: `NACHJUSTIERUNG` heißt, der Ursprung ist höchstens 72 h alt, `Altfehler` heißt, der Fix trifft älteren Code. Beides wird ausgewertet. „Offen" ist ein Fix, dessen Kurz-Hash noch nicht im Log unten steht; wer das Log fortschreibt, ergänzt dafür eine Spalte mit dem Hash.

## Ablauf

1. **Klasse bestimmen.** Je offenem Fix: Commit und Diff lesen und die **Fehlerklasse** benennen, nicht den Einzelfall („Rat heißt je Portal anders", nicht „Portal X nummeriert").
   **Fertig, wenn:** jeder offene Fix eine Klasse in einem Satz hat.

2. **Prüfung wählen**, die höchste Stufe der Leiter, die die Klasse trägt:

   | Stufe | Meldet | Wo |
   |---|---|---|
   | Konventionstest | beim Schreiben, vor dem Deploy | eigener `test_*.py`, der den Quelltext liest (Muster `test_sql_laufend_konvention.py`) |
   | Golden-Korpus | vor dem Deploy, mit jeder betroffenen Kommune als Diff | `korpus.py` (echte Gremiennamen und Rollen gegen `classify_art`, `aemter.amt`, `amt_aus_name`) |
   | Pflicht-Kopplung | beim Einbau einer Kommune | Test, der Registry gegen Kopplung hält (`docs/kommune-einbauen.md` Schritt 3) |
   | Invariante | nach dem Lauf, per Mail | `abdeckung.befunde` (Personen, Gremien) bzw. `paritaet.py` (Vorlagen, Sitzungen), Katalog in `docs/abdeckung-pruefen.md` |
   | Struktur-Prüfung der Quelle | im Lauf, bevor geschrieben wird | Adapter wirft (Muster `adapter_allrisnet._pruefe_sperre`), dann greift der strikte Lauf und schreibt nichts |
   | Test-Riegel | lokal statt erst in CI | `conftest.py` |
   | keine | | reiner Logikfehler, dessen Test der Fix schon mitbringt |

   Eine Prüfung ist nur dann gut, wenn sie **lockerer ist als der Filter**, den der Fix einbaut: `person_merge.ist_platzhalter` filtert die bekannten Formen, `abdeckung._EINRICHTUNG` meldet die nächste unbekannte.
   **Fertig, wenn:** jede Klasse eine Stufe hat, oder „keine" mit Grund.

3. **Gegen den Fehlerstand beweisen.** Die neue Prüfung muss den Stand VOR dem Fix fangen: Konventions- und Korpus-Test gegen `git show <fix>^:<datei>`, Invariante gegen die Live-Daten, als der Fehler bestand, oder gegen eine Fixture. Danach über alle Kommunen messen: was sie heute live findet, ist der erste Befund (und gehört an die zuständige Sitzung).
   **Fertig, wenn:** jede neue Prüfung am Vorher-Stand rot ist und am heutigen Stand nur echte Befunde zeigt.

4. **Eintragen.** Per TDD bauen, Katalog in `docs/abdeckung-pruefen.md` nachziehen, dann eine Zeile je Fix in das Log unten.
   **Fertig, wenn:** `nachjustierungen.py` ohne `--alle` keinen der ausgewerteten Fixes mehr zeigt.

## Log

| Klasse | Prüfung |
|---|---|
| Merge-Regel führt Nachbarn zusammen (gleichnamige Menschen in zwei Ämtern) | Invariante `rat_doppelt`: laufendes Ratsmandat in zwei nicht verschachtelten Kommunen. Live-Erstbefund: ein Verwaltungsblock in der Ratsliste, seitdem zählen „Verwaltung", Gäste und Protokoll nicht als Ratsmitglied |
| Laufend von Hand gefiltert (`date('now')`, `bis IS NULL`) | Konventionstest `test_sql_laufend_konvention`; Python-Handfilter (`not m.get("bis")`) sieht er nicht |
| `amt_aus_name` schneidet Namen ab bzw. verliert zusammengesetzte Ämter | Golden-Korpus `amt_aus_name`: jedes echte Amt bis zum Ratsvorsitz als Namenspräfix, Ergebnis festgehalten (auch ein `null`, der Korpus meldet Änderungen, keine Lücken) |
| Rat heißt je Portal anders | Golden-Korpus `classify_art` (vor dem Deploy) plus Invariante `rat_fehlt` (nach dem Lauf) |
| Spitzenamt steht je Portal an anderer Stelle | Invariante `spitzenamt_fehlt`, Golden-Korpus `amt` für die Rollen |
| Fraktion ohne das Wort bzw. Ende in der Zukunft | Invariante `fraktion_quote`/`fraktion_einbruch`, je Rat mit `RAETE_OHNE_FRAKTION` |
| Platzhalter und Vereinsnamen als Person | Invariante `name:` um Einrichtung im Namen (Verband, Verein, Schule, GmbH, e.V.) und Ziffer am Namensanfang erweitert. Live-Erstbefund unter anderem in Sande |
| Test nutzt still die lokale `ratsmonitor.db`, die CI nicht hat | Test-Riegel `conftest.py` |
| Zeilen ohne Gremien-Link verworfen (älteres ALLRIS-classic-Layout) | Invariante `fraktion_quote` (das Portal fiel darüber auf) |
| gescrapter Name ungeescaped im Mail-HTML | keine: Test kam mit dem Fix (`test_gescrapte_namen_landen_escaped_im_html`) |
| „gesehen" umfasst Nicht-Angezeigtes | keine: reine Frontend-Logik, Tests in `frontend/lib/besuch.test.ts` kamen mit dem Fix |
| Singular bei einer Kommune | keine: Textdetail |
| Fix trifft nur einen von zwei Geschwister-Parsern (ALLRIS classic ↔ net): ein Portal behielt über hundert Phantomstationen | Die Regel liegt an EINER Stelle (`scrape_vorlagen.IST_SITZUNGSZEILE`), beide Parser importieren sie; Prüfung im Einbau-Rezept, Schritt 0 („Nachzug": Geschwister-Parser und Altkommunen am Live-Index zählen) |
