# Personen-Feature: Betrieb und Wartung

Klickbare Mandatsträger mit Profilen (`/personen`, `/person/<id>`). Gebaut wird alles vom
wöchentlichen Job `build_personen_all.py --all` (eigener Cloud-Run-Job, Scheduler montags
5 Uhr Europe/Berlin, Deadman `HC_PING_PERSONEN`). Er scrapt alle Kommunen samt
Personen-Detailseiten in eine frische SQLite, cacht Portraits nach GCS und schreibt
`gremien.json`, Personen-Index und Registry. Job-Anlage: [infra.md](infra.md) und
[runbook.md](runbook.md); Alarm-Semantik: [alarme.md](alarme.md), „Ausgefallene Kommune im
Personen-Job"; fachliche Regeln: [personen-gremien.md](personen-gremien.md).

Lokaler Trockenlauf ohne GCS-Schreiben und ohne Ping: `build_personen_all.py --all --local`
(Ausgabe nach `./_local_out` und in die DB).

## 1. Design-Fakten (damit nichts kaputtgeht)

- **COALESCE-Upserts:** `upsert_person`/`upsert_mitgliedschaft` überschreiben Anreicherungs-
  und Datumsfelder nur mit **nicht leeren** Werten (`COALESCE(excluded, existing)`); `name`
  bleibt autoritativ. So löscht ein barer Lauf keine angereicherten Werte und umgekehrt.
- **Snapshot braucht fortschreitendes `run_ts`:** `close_stale` schließt offene
  Mitgliedschaften mit `last_seen < run_ts`. Ein Re-Run **am selben Tag** schließt nichts
  (gewollt). `run_ts` ist in den Scrape-Funktionen injizierbar (Default `date.today()`), nur
  für Tests genutzt.
- **Ephemere DB, stabile IDs:** Die `canonical_id` wird deterministisch aus dem Anker
  (kleinste Member-ID) gehasht, deshalb bleiben IDs auch ohne persistente DB stabil. Nur EIN
  Lauf über **alle** Slugs, damit der Voll-Rebuild-Index keine Personen fehlender Kommunen
  verliert; eine ausgefallene Kommune behält ihren letzten Stand (`stammdaten_stand.py`).
- **`gremien.json` + Personen-Index sind EINE Konsistenz-Domäne:** `build_personen_all.run`
  schreibt beide **nur gemeinsam bei gesundem Lauf** und **erst nach** `save_canonical_ids`
  (sonst wäre `person_ref` einen Lauf alt). Nicht wieder auseinanderziehen.
  **Das gilt auch für die Anzeige der Partei:** Mandatsträgerliste und Dossier lesen sie aus
  `personen-index.json` (`s3personen._parteien`), das Gremien-Popover aus `gremien.json`
  (`mitglieder[].partei`, `s3gremien._partei_zusatz`). **Zwei Speisewege, EINE Regel:** Die
  Partei erscheint nur, wenn die Fraktionsangabe sie nicht ohnehin nennt. Wer die Regel an
  einer Stelle ändert, ändert sie an beiden.
  Beide Wege erben die Datenlage der Spalte `personen.partei`. **Die ist an der Quelle
  gefiltert** (`adapter_oparl._partei_aus_tabelle` → `person_merge.normalisiere_partei`): eine
  „Herkunft"-Spalte mischt Parteien mit Beiräten, Kirchen, Gewerkschaften,
  Amtsbezeichnungen, Schulvertretungen und Gruppen. Anerkannt wird nur ein bekannter
  Parteiname (samt Schreibvarianten), eine Wählergemeinschaft oder ein kurzes
  Großbuchstaben-Kürzel; im Zweifel **kein** Wert statt eines falschen. Die Vereinheitlichung
  der Schreibweise ist derselbe Mechanismus wie bei den Fraktionen: normalisiert wird der
  Vergleichsschlüssel, angezeigt eine Vorzugsschreibweise (Grünen-Schreibweisen →
  „Bündnis 90/Die Grünen", „parteilos"-Schreibweisen → „parteilos"). Tests:
  `test_person_partei_quelle.py`.
- **Die Mandatsträgerliste zeigt den Amtsstand, nicht das Archiv.** Der Index trägt dafür
  `aktuell`/`gremien`/`titel` (Schema in [gcs-layout.md](gcs-layout.md)), die Liste blendet
  Ehemalige über die Pille „Auch ehemalige" ein und kennzeichnet sie dann. Drei Regeln, die
  man dem Code nicht ansieht: (1) ein FEHLENDES `aktuell` heißt „amtierend", sonst wäre die
  Liste zwischen Deploy und nächstem Wochenlauf leer; (2) eine Person ganz ohne erfasste
  Mitgliedschaft gilt als amtierend (Quellenlücke ist kein Ausscheiden); (3) die Kopf- und
  Fußzahlen zählen nur Amtierende.
- **Eine geänderte Merge-Regel erzeugt Scheinabgänge:** Fasst `person_merge._norm_frak` zwei
  Schreibweisen neu zusammen (etwa Leerzeichen um Trennzeichen), verschwindet beim nächsten
  Wochenlauf eine `canonical_id`, und `person_changes.diff` meldet dafür ein
  `ausgeschieden`-Ereignis, obwohl niemand ausgeschieden ist. Eine Mail entsteht daraus nur,
  wenn jemand genau diese Person beobachtet; für „N.N." und Rollenplatzhalter ist das
  ausgeschlossen.
- **`gremien.json` kennzeichnet aufgelöste Gremien** (`aufgeloest: true`), aber nur bei
  positivem Beleg (es gab Mitgliedschaften, alle sind beendet). Eine leere
  `mitglieder`-Liste ist KEIN Beleg: Fachbereiche mancher Portale und die Bürgerforen führen
  an der Quelle gar keine Mitglieder.
- **OParl-Portale: Stammdaten aus OParl** (`scrape_gremien_oparl`), ALLRIS nur Fallback; die
  Gremien-IDs sind org-basiert (`gr_<id>`).
- **Foto/Kontakt nie aus OParl** (liefert beides nicht), sondern aus den HTML-Seiten:
  SOMACOS `pe0051` und, für OParl-Portale auf ALLRIS, der **ALLRIS-Publickiosk**
  (`KP020?KPLFDNR=<source_id>` = `detail_url` der OParl-Person; Parser
  `adapter_oparl.parse_kiosk_person`, Netz-Shell `scrape_stammdaten._oparl_enrich`). Das
  Kiosk-Portrait hängt an einer **Wicket-Resource-URL, die nur in der Session der
  Seitenauslieferung gilt**, deshalb laufen Seite und Bild über dieselbe `requests.Session`.
  `foto` im Profil = `s3util.cdn_url(foto_key)`; ohne gecachtes Foto ist `foto` null (kein
  Hotlink-Fallback).
- **Redaktionelle Merge-Kuratierung:** Eingeloggte Nutzer können auf Profilen „Ja,
  zusammenführen" (bei „Möglicherweise dieselbe Person") bzw. „Zusammenführung aufheben"
  klicken. Der Klick schreibt NUR einen Override nach `overrides/person-merge.json` im
  **privaten** Bucket (mit Audit: E-Mail + Zeitstempel, also PII); wirksam wird er **erst beim
  nächsten Wochenlauf** (die UI nennt den Termin aus `naechsterAbgleich()` in
  `frontend/lib/person-merge-curation.ts`; ändert sich der Scheduler-Cron, dort nachziehen).
  Der Job merged Repo-YAML (`data/person_merge_overrides.yaml`) und Bucket-JSON
  (`build_personen_index.merge_override_sources`); das App-Konto braucht dafür Leserechte auf
  dem privaten Bucket. **Fail-hard:** Kann der Lauf das Bucket-Dokument nicht lesen
  (403/Netz), stirbt er bewusst (kein Write, kein Ping, also Deadman-Alarm), sonst würde ein
  Lauf ohne Overrides vorgemerkte Zusammenführungen wieder auftrennen. Fehlendes Objekt oder
  leerer Bucket sind in Ordnung. Sofort-Anwendung für den Einzelfall: den Personen-Job von
  Hand starten (`gcloud run jobs execute <personen-job> --region <region>`).
- **Platzhalter-Guard in `cache_foto`:** `default*`-Dateinamen (etwa `default_m.svg`),
  SVG-Inhalte und bekannte Platzhalter-Hashes (`_PLACEHOLDER_MD5`, etwa das ALLRIS-Kiosk-JPEG
  „Leider noch kein Bild vorhanden.", das mit 200/image/jpeg kommt) werden nie gecacht.
  Personen ohne echtes Portrait zeigen die Initialen, nie ein Platzhalterbild.
- **Netzlast:** SOMACOS macht einen `pe0051`-Request pro Person; der Job-Timeout ist deshalb
  großzügig.

## 2. Bekannte Grenzen

- **`UNIQUE(person_id, gremium_id, rolle)`**: dieselbe Rolle im selben Gremium über zwei
  getrennte Perioden kollabiert zu einer Zeile (ein Tabellen-Rebuild wäre nötig). Entschärft,
  nicht behoben: der OParl-Mapper faltet die Perioden selbst (`adapter_oparl._falte_perioden`:
  früheste `von`, `bis` nur, wenn keine Periode mehr läuft), und `upsert_mitgliedschaft`
  löscht ein gespeichertes `bis`, wenn eine datierte Quelle die Mitgliedschaft als laufend
  meldet. Ohne das entschied die Reihenfolge der API, welches Datum in der Zeile landete, und
  amtierende Ratsmitglieder galten als historisch. Was weiterhin fehlt: die einzelnen
  Perioden sind nicht einzeln abfragbar (eine Zeile trägt Anfang der ersten und Ende der
  letzten).
- **`behandelt`/`eingebracht` gedeckelt** (50/100): der Frontend-Zähler zeigt dann die
  gedeckelte Anzahl, nicht die echte Gesamtzahl.
