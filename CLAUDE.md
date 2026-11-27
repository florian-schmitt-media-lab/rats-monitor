# Ratsmonitor

## Worum es geht

Ratsmonitor ist ein Recherche- und Frühwarnwerkzeug für Lokalredaktionen. Er sammelt die
Unterlagen kommunaler Ratsinformationssysteme (Vorlagen, Protokolle, Tagesordnungen) aus
vielen Kommunen-Portalen an einer Stelle, macht sie durchsuchbar und meldet Neues zu
verfolgten Themen. Entstanden ist er zusammen mit einer Pilot-Redaktion in der Region
Osnabrück und Emsland.

**Adressat sind Redakteurinnen und Redakteure einer Lokalpolitik-Redaktion.**
Kommunalpolitische Unterlagen liegen über viele Kommunen-Portale in verschiedenen RIS verstreut,
jedes mit eigener Suche, eigenen Doktypen und teils nur als Bild-Scan — recherchierbar ist
das faktisch nicht. Ratsmonitor führt das an einer Stelle zusammen, damit die Redaktion

- **auf dem Laufenden bleibt** — neue Vorlagen, Beschlüsse und (spät veröffentlichte)
  Protokolle laufen stündlich automatisch ein, statt dass jemand jedes Portal abklappert;
- **Themen über Jahre verfolgen kann** — ein Vorgang (Baugebiet, Schulstandort, Windpark)
  bleibt über Sitzungen, Gremien und Wahlperioden hinweg auffindbar; deshalb der Volltext
  (inkl. OCR gescannter Protokolle) und mittelfristig das 12-Jahres-Archiv;
- **schnell einsteigen kann** — Kurzzusammenfassungen, Themen/Entitäten und Personendossiers
  senken die Einstiegshürde in einen 60-seitigen Vorlagen-PDF-Stapel;
- **nichts verpasst** — Alarme/Updates, wenn zu einem verfolgten Vorgang etwas Neues erscheint.

Kurz: nicht „Archiv um des Archivs willen", sondern ein Recherche- und Frühwarn-Werkzeug für
den redaktionellen Alltag. **Das ist der Maßstab bei Feature-Entscheidungen:** Hilft es einem
Lokalredakteur, ein Thema schneller zu finden, einzuordnen und im Blick zu behalten?

**Architektur:** stündlicher Cloud-Run-Job holt die eingetragenen Kommunen-Portale (ab Werk
27 Kommunen) → PDFs +
Metadaten in GCS → aggregierter JSON-Index → öffentliche Next.js-Demo (`frontend/`).
**Core** (kennt das DB-Schema, kommunenübergreifend) + **Adapter** (pro RIS-Familie ein
Sammler → normalisierte Records → `store`). Jeder Adapter trägt eine `CITIES`-Registry: eine
neue Kommune einer bekannten RIS-Familie ist ein Registry-Eintrag, kein Code — für ein AMT
gilt das nicht (`docs/kommunen.md` §1).

**Erfasst je Vorlage:** Vorlage-PDF + Anlagen + Beratungsfolge.
**Je Sitzung:** Protokolle/Niederschriften, Beschlussübersichten, Tagesordnungen, Einladungen.

Welche Kommune auf welchem Adapter liegt: [docs/kommunen.md](docs/kommunen.md) §1. Welche
Portale ihre robots.txt erlaubt: [docs/robots-befund.md](docs/robots-befund.md).

## Konventionen

- **Ordner:** Python-Code, Tests und Testdaten liegen in `pipeline/` (flache Imports, Arbeitsordner
  für `pytest` und alle Python-Befehle aus `docs/`), die Setup-Skripte in `scripts/` (Aufruf aus dem
  Stamm: `bash scripts/<skript>.sh`). Das `Dockerfile` im Stamm kopiert `pipeline/*.py` flach nach `/app`,
  die Jobs rufen ihre Skripte deshalb ohne Ordner auf (`--args=build_summaries.py`).
- **Neue Features immer test-first** (Red-Green-Refactor): erst der rote Test, dann die
  Implementierung.
- **Cloud-Zeitstempel sind UTC:** `gcloud`, Cloud-Logs und Job-Zeitstempel vor der Ausgabe
  in Berliner Zeit umrechnen (`TZ=Europe/Berlin date -d …`), die Scheduler laufen in
  `Europe/Berlin`.
- **Langläufer laufen als Cloud-Run-Job, nicht lokal**: Backfill, Volltext-Rebuild,
  Bestands-Reparatur, Stammdaten über alle Kommunen. Rezepte in [docs/runbook.md](docs/runbook.md).

## Regeln, die überall gelten

- **Abgerufen wird nur, was die robots.txt erlaubt, und nur über `make_session`.** Jede
  Session aus `scrape_vorlagen.make_session` prüft vor dem Abruf die robots.txt des Hosts
  (`robots_txt.py`, RFC 9309), auch für Redirect-Ziele, und meldet sich ehrlich als
  `RatsMonitorBot/1.0` (`RATSMONITOR_USER_AGENT`). Ein Verbot wirft `RobotsVerboten`, die
  Kommune scheitert ohne Retry. Gates (Captcha, Browser-Prüfung) werden erkannt und gemeldet,
  nie gelöst. Dokumente aus dem Bucket mit Rückfall aufs Portal lädt `dokument_abruf.laden`.
  Direkte `requests`/`urlopen`-Aufrufe sind nur für eigene Dienste und bezahlte APIs erlaubt,
  je Zeile oder Funktion mit `# http-konvention: <Grund>` (`test_http_konvention.py`). Neue Kommune: zuerst `robots_befund.py --url`.

- **Eine Regel, drei Speisewege.** Dossier, Mandatsträgerliste, Gremien-Popover und die Links
  in den Kurzzusammenfassungen sind getrennte Ausgabewege desselben Sachverhalts. Eine Regel
  gehört deshalb an **eine** Stelle vor allen Ausgabewegen: nach Python an die Quelle, wo die
  Daten entstehen (`s3gremien._partei_zusatz`, `aemter.py`, `gremien.kommune`); was im Frontend
  bleiben muss, in ein `lib/`-Modul (`lib/gremien`), nie in eine Ansicht. Wer eine Ansicht
  dazubaut, muss die anderen enumerieren, sonst erbt sie nur der zuerst gebaute Weg.

- **Additiv, nie ersetzend.** Ein neues Feld tritt neben das alte, ein Rebuild ergänzt statt
  zu überschreiben, und ein leerer Wert ersetzt nie einen gefüllten. Ein ersetzender Lauf
  macht sonst still Bestand kaputt — ohne Fehler, ohne Log.

- **Im Zweifel zeigen, nicht verstecken; und lieber schweigen als raten.** Ein fehlendes Feld
  heißt „amtierend"/„aktuell", nicht „ehemalig"; ein leeres Gremium heißt nicht „aufgelöst".
  Wo die Angabe fehlt, sagt die Ansicht nichts, statt eine falsche Tatsachenbehauptung
  aufzustellen.

- **Ein stiller Ausfall wirft nichts.** Status 200 mit null Zeilen ist hier die typische
  Defektform: umgebautes RIS, Gate-Seite, auf AJAX umgestellte Suche. Der Deadman kennt nur „geworfen oder nicht" — wer einen neuen Pass oder eine neue
  Pipeline anschließt, braucht ein eigenes Leer-Signal (der Leerlauf-Wächter überwacht nur den
  Vorlagen-Pass). Eine neue Kommune braucht dabei nichts: ein unbekannter Slug läuft auf
  `SCHWELLE_UNBEKANNT`. Fälle: [docs/alarme.md](docs/alarme.md).

- **Abdeckung misst man je Kommune gegen Invarianten.** Eine RIS-Familie legt dieselbe
  Angabe je Portal an eine andere Stelle (Amt im Namen, im Titelfeld, in der Fraktionsspalte;
  der Rat als „Gemeindevertretung"), und die Lücke zeigt sich nur als Quote („0 von 24
  Bürgermeistern"). Nach jeder Änderung an Adapter, Parser oder Stammdaten und nach dem Lauf,
  der sie ausliefert, laufen die Invarianten über **alle** Kommunen; ein Befund wird an der
  Quelle nachgesehen und über alle Familien nachgezogen. Ablauf und Katalog:
  [docs/abdeckung-pruefen.md](docs/abdeckung-pruefen.md).

- **Sidecars sind die Wahrheit, die Indexe sind Ableitungen.** `<slug>/meta/<source_id>.json`
  entsteht im selben Schritt wie das PDF. Wer einen **gelesenen** Stand verändert, schreibt
  über `s3util.cas_update` (modul-eigenes `_cas`), nie unbedingt — sonst macht der zweite
  Schreiber die Änderung des ersten spurlos rückgängig.

- **Das Aktuell-Fenster von `explorer.json` geht an jeden Explorer-Besucher, soweit
  es sein Gebiet betrifft** (vier Teile je Gebiet, gemessen am größten Gebiet ~5,5 MiB). Jedes Feld im
  Index kostet Bandbreite bei jedem Besucher; neue Angaben kommen als eigenes, schlankes
  Artefakt mit Server-Join. Das ist die erklärte Skalierungswand, sie wächst mit den
  Kommunen eines Gebiets; die Vercel-Grenze je Antwort (19,07 MiB) fangen die Teile ab
  (`frontend/docs/daten-und-caching.md`).

- **Eine Bremse muss dauerhaft am Job hängen — einen Lauf wegzulassen genügt nicht.** Der
  stündliche Lauf holt still nach, was ein Einmal-Lauf ausgelassen hat (OCR,
  Kurzzusammenfassungen). Kostenentscheidungen brauchen eine Env am Job, kein einmaliges
  Pausieren.

- **PII gehört in den privaten Bucket** `example-ratsmonitor-private` (Feedback, Abos,
  Analytics-Journal), nie in den public-read Daten-Bucket.

- **Was die Redaktion sieht oder bekommt, misst PostHog mit.** Eine neue Aktion,
  Seite, Abo-Art oder Mail zieht im selben Zug Ereignis, Export und Dashboard-Kachel
  nach. Jede UI-Änderung: Melder in `frontend/lib/analytics/` + `FEATURE_REGISTRY`
  (bei `arbeit: true` auch `analytics_hogql.ARBEIT_FEATURES`), sonst trägt die
  Datei `// analytics: <Grund>`; `pnpm exec vitest run lib/analytics` prüft das, der
  Stop-Hook `analyse-erinnerung` erinnert daran
  ([frontend/CLAUDE.md](frontend/CLAUDE.md) § Nutzungs-Analyse).

- **Nachlesen statt schätzen.** Farbwerte, Adapter-Zuordnungen, Kommunen-Stände, Key-Schemata
  stehen unten in `docs/`. Die Detail-Referenzen sind **vor** der jeweiligen Arbeit zu lesen.

## Ausgelagerte Referenz-Docs

| read | when |
|---|---|
| [docs/kommune-einbauen.md](docs/kommune-einbauen.md) | **neue Kommune** anschließen: zuerst die fix-Commits seit dem vorigen Einbau auswerten (Schritt 0), dann Rezept mit Fertig-Kriterien und Fallen; nach jedem Einbau dort nachtragen |
| [docs/nachjustierungen.md](docs/nachjustierungen.md) | wöchentlich und nach einem Tag mit mehreren Fixes: fix-Commits auswerten, je Fehlerklasse eine automatische Prüfung bauen |
| [docs/abdeckung-pruefen.md](docs/abdeckung-pruefen.md) | Adapter, Parser oder Stammdaten geändert, Lauf mit neuer Logik durch, Redaktion meldet falsche oder fehlende Angabe — Invarianten je Kommune messen und nachziehen |
| [docs/kommunen.md](docs/kommunen.md) | Adapter, Scraping-Fenster oder Pipeline-Abdeckung — und bei **jeder** Änderung mitpflegen: neue Kommune, Adapter-Umbau, neues Gate- oder robots.txt-Verhalten, geänderter Horizont, neue Pipeline oder neuer Cron, geänderte Abdeckungszahlen |
| [docs/adapter-eigenheiten.md](docs/adapter-eigenheiten.md) | Adapter, Parser oder Scraper wird angefasst — warum Gate-Erkennung, robots.txt-Prüfung, OParl-Wahl und Titel-Merge so sind |
| [docs/robots-befund.md](docs/robots-befund.md) | vor dem Einbau einer Kommune, und wenn eine Kommune mit `RobotsVerboten` scheitert: was die robots.txt je Portal erlaubt (erzeugt von `robots_befund.py`) |
| [docs/module.md](docs/module.md) | Einstieg in unbekannten Pipeline-Code: welches Modul kann was |
| [docs/infra.md](docs/infra.md) | Infra, Deploy, Cloud-Run-Job, Scheduler, healthchecks, IAM oder Kosten |
| [docs/runbook.md](docs/runbook.md) | Test-, Deploy- oder Setup-Rezept gesucht; Langläufer steht an |
| [docs/gcs-layout.md](docs/gcs-layout.md) | Storage-Keys, Index-Schema oder ein neues Artefakt |
| [docs/index-konsistenz.md](docs/index-konsistenz.md) | `explorer.json`/`sitzungen.json`/`gremien.json` wird geschrieben, oder ein Eintrag fehlt still |
| [docs/alarme.md](docs/alarme.md) | Alarm-Mail, Deadman-Ping, Wächter — oder ein Lauf meldet falsch bzw. gar nicht |
| [docs/volltext-ocr.md](docs/volltext-ocr.md) | Volltext-Index, Seitendeckel, Sidecar-Extraktion oder Document AI |
| [docs/zusammenfassungen.md](docs/zusammenfassungen.md) | Kurzzusammenfassungen, Beschluss-Status oder Protokollauszüge |
| [docs/personen-gremien.md](docs/personen-gremien.md) | Mandatsträger, Gremien, Ämter, Fraktion oder Partei |
| [docs/sitzungen-termine.md](docs/sitzungen-termine.md) | Sitzungstermin, Uhrzeit, Ort oder das Matching von Gremiumsnamen |
| [docs/storyalarm.md](docs/storyalarm.md) | Storyalarm: Funde, Nachtlauf-Detektor, Recherche-Agent, Fund-Import, Abo `storyalarm`, Reiter `/storyalarm` und seine Querverweise |
| [docs/themen-abo-plan.md](docs/themen-abo-plan.md) | Themen-Abo: Regel, Urteil, Zustellung, nachträgliches Bearbeiten |
| [docs/gremien-abo.md](docs/gremien-abo.md) | Gremien- oder Sitzungs-Abo: Diff, Zuordnung, Sammelmail, Abmeldelink v2, Zusatz-Empfänger, Job `gremien-abo-lauf` |
| [docs/analytics.md](docs/analytics.md) | Nutzungs-Analyse: Journal, Rollup, Pseudonymisierung |
| [frontend/docs/marke-und-css.md](frontend/docs/marke-und-css.md) | gestalterische Arbeit jeder Art (Styling, Screenshot, PDF): Token-Schichten, Farb- und Schriftwerte nie schätzen |
| [docs/personen-feature-golive-handoff.md](docs/personen-feature-golive-handoff.md) | Betrieb/Wartung des Personen-Features: Wochenjob, COALESCE-Upserts, Snapshot-`run_ts`, Merge-Kuratierung, bekannte Grenzen |
| [frontend/CLAUDE.md](frontend/CLAUDE.md) | jede Frontend-Arbeit |

<!-- BEGIN:nextjs-agent-rules -->

# Next.js: ALWAYS read docs before coding

Before any Next.js work, find and read the relevant doc in `node_modules/next/dist/docs/`. Your training data is outdated — the docs are the source of truth.

<!-- END:nextjs-agent-rules -->
