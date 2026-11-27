---
name: kaltstart-messen
description: Kalttest der Ratsmonitor-Live-Seite. Misst, welche Seite oder Interaktion auf kalter Instanz deutlich zu langsam ist, stellt es nach, behebt es und belegt den Gewinn. Verwenden bei „Kaltstart testen", „Live-Seite ist langsam", „Ladezeit messen", „Performance-Test", „warum dauert der Klick so lange", „Suche hängt beim ersten Mal", und nach größeren Umbauten an Loadern, Caching, ISR, Region oder Such-Dienst.
---

## Diesen Skill fortschreiben

Hält eine Anweisung hier nicht, was sie verspricht, oder baust du dir einen Weg, den der
nächste Lauf wieder bräuchte, trägst du das hier ein: an der Stelle der alten Anweisung,
mit Erkennungsmerkmal und dem Weg, der durchging, kopierbar. Eingetragen wird nur, was in
diesem Lauf ausgeführt und am Endzustand gesehen wurde. Was nur diesen Lauf beschreibt
(Zählerstände, Datum), gehört in die Commit-Nachricht.

**Lokal für diesen Skill.** Warum eine Seite ISR ist, wie die Loader cachen und was an den Indexen hängt, steht in `frontend/docs/daten-und-caching.md`; eine Korrektur daran gehört dorthin. Hier bleibt, wie gemessen wird, und die Referenzwerte.

# Kaltstart messen

Der Maßstab ist die Redaktion: wenige Nutzer, Minuten zwischen zwei Klicks. Für sie ist die **kalte** Instanz und der **abgelaufene** Cache der Normalfall, nicht die Ausnahme. Gemessen wird deshalb auf der Live-Domain, zuerst kalt, dann warm; lokal (`next start`) nur zum Eingrenzen einer Ursache.

**Deutlich zu langsam** heißt: ein Klick, der länger als ~1,5 s ohne Ergebnis bleibt, oder ein Seitenaufruf, der kalt über ~3 s braucht. Die Referenzwerte unten sind der Stand nach der letzten Runde; wer schlechter liegt, hat eine Regression.

**Was schon wacht:** `pnpm build` (auch auf Vercel) fährt Vitest und danach den Routen-Wächter (`frontend/scripts/routen-waechter.mjs`), der jede still dynamisch gewordene Seite abweist; die Ursachen-Invarianten stehen in `frontend/lib/perf-invarianten.test.ts`. Die Wirkung misst täglich um 05:30 der Cloud-Run-Job `ratsmonitor-kalttest` (`kalttest.py`) gegen die Budgets in `frontend/perf-budgets.json` und meldet über healthchecks. Meldet er einen Budget-Riss, ist dieser Skill der Weg zur Ursache.

Die Skripte liegen in `scripts/` neben dieser Datei. Sie holen das Abnahme-Cookie selbst (`frontend/scripts/abnahme-cookie.mjs`, Test-Identität, s. `frontend/docs/zugang-und-login.md`).

## Ablauf

1. **Kalt machen.** Ein frischer Production-Deploy startet alle Vercel-Instanzen neu: `git commit --allow-empty -m "chore: Kalttest" && git push`. Gemessen wird **sofort** nach `Ready`, im selben Bash-Aufruf: fünf Minuten nach `Ready` lief die Gremium-Instanz schon 240 s mit allen Indexen im Speicher (2026-10-02, `prozess 239.8 s` in `gcs-log.sh`), die Messung war warm. `vercel ls` schreibt die Tabelle auf stderr, deshalb `2>&1`; die Spalte Age steht in Sekunden, solange der Deploy frisch ist:
   ```
   sleep 20; for i in $(seq 1 60); do L=$(vercel ls --prod --cwd frontend 2>&1 | grep -m1 "https://"); echo "$L" | grep -q "Ready" && echo "$L" | grep -qE "^\s+[0-9]+s " && break; sleep 5; done; echo "$L"; <messung>
   ```
   Den Such-Dienst macht eine neue Revision kalt (Env `COLDBUST`, `docs/infra.md`). Fertig, wenn die erste `[gcs-laden]`-Zeile der Messung `prozess` unter ~3 s zeigt.

2. **Routen-Karte ziehen.** `vercel inspect <deployment-url> --logs` listet am Ende die Routen: `○` statisch, `●` ISR auf Abruf, `ƒ` dynamisch. Jede `ƒ`-Seite, die einen der großen Indexe lädt, rendert bei jedem Aufruf neu und ist Verdächtige Nummer eins. Bewusst dynamisch waren am 2026-09-24: `/personen` (liest `?p=`), `/gremium/…` (liest `?stand=`), `/pdf`, `/feedback`, `/statistik`, `/themen-monitoring/…` und die schmalen API-Routen. Jede andere `ƒ`-Seite gehört in die Messung. Fertig, wenn jede `ƒ`-Seite mit Index-Zugriff entweder begründet dynamisch ist oder auf der Fix-Liste steht.

3. **Server messen.** Direkt nach dem Deploy, in dieser Reihenfolge:
   - `scripts/routen.sh` (jede Route zweimal: `1` kalt, `2` warm),
   - `scripts/detail-kalt.sh 8` (nie besuchte Vorlagen, also erste ISR-Erzeugung: die erste Zeile ist die kalte Instanz),
   - `scripts/gcs-log.sh 10m` (welche GCS-Datei wie lange lud).
   Liegt eine Antwort weit über der längsten `[gcs-laden]`-Zeile derselben Anfrage, steckt die Zeit im Rendern, nicht im Laden: dann lokal mit echten Daten jeden Schritt der Seite einzeln stoppen (eine Vitest-Datei unter `lib/`, die die Loader aufruft; `console.log` verschluckt Vitest, `process.stderr.write` kommt durch). `x-vercel-id: fra1::fra1::…` im Antwort-Header bestätigt die Region. Fertig, wenn jede Zeile über der Schwelle eine benannte Ursache hat.

4. **Such-Dienst messen.** `scripts/suche-latenz.sh 14`: p50/p90 der echten Nutzer-Suchen und jeder Aufruf über 5 s. Kaltstarts zeigen sich als 10–20 s auf `/warmup` oder `/search`. Fertig mit Zahlen für `/search` und `/warmup`.

5. **Im Browser klicken.** `agent-browser --session <eigene-session>`, Cookie wie in `frontend/docs/zugang-und-login.md`, auf der Live-Domain. Jeder Weg einmal kalt:
   - Heute laden (`performance.getEntriesByType("navigation")[0]`: `responseEnd`, `domContentLoadedEventEnd`, `decodedBodySize`),
   - Klick auf einen Vorlagentitel in Heute und im Explorer (Zeit bis zum URL-Wechsel; `prefetch={false}` heißt, der Klick wartet auf den Server),
   - Explorer laden, Filter-Pille, „Archiv laden", Volltextsuche mit einem Begriff,
   - Mandatsträger: Person in der Liste anklicken, Gremium-Seite, Gebiet-Modal.
   Filter-Klicks misst ein `PerformanceObserver` vom Typ `event` (`durationThreshold: 16`), nicht die Uhr um `el.click()`: React rendert nach dem Klick weiter. Gruppen der Trefferliste sind zugeklappt, Karten-Links gibt es erst nach dem Aufklappen. Fertig, wenn jeder Weg eine Zahl hat.

6. **Beheben, dann belegen.** Neue Features und Fixes mit `/tdd` (Projektregel). Nach dem Deploy denselben Messschritt wiederholen, der den Fehler gezeigt hat, auf einer frisch kalten Instanz. Fertig, wenn die Zahl unter der Schwelle liegt und die Referenzwerte unten fortgeschrieben sind (Datum, vorher, nachher, Commit).

## Bekannte Ursachen

Was schon einmal der Grund war, zuerst prüfen:

- **Funktions-Region.** Vercels Default ist `iad1` (Washington). Die Loader ziehen ~50 MB aus GCS Frankfurt; in `iad1` ging das über den Atlantik. `frontend/vercel.json` pinnt `fra1`.
- **Still dynamisch.** Fängt seit 2026-09-24 der Routen-Wächter im Build; bewusst dynamische Seiten stehen mit Grund in `frontend/lib/routen-erwartung.ts`. `await searchParams`, `cookies()` oder `headers()` im Render-Baum macht eine Seite zu `ƒ`. So war „/" bis 2026-09-24 dynamisch (Alt-Link-Umleitung, jetzt in `next.config.ts`). Ein dynamisches Segment braucht `generateStaticParams` (leeres Array), sonst ist es trotz `revalidate` dynamisch (`lib/detailseiten.ts`).
- **CPU vor dem ersten Byte.** Eine Regex je Person mit `\p{…}` kostete 0,9 s lokal und ~4 s auf Vercel bei jeder frischen Instanz (`lib/summary-person-links.ts`). Alles, was einmal je Index gebaut wird (Lookups, Maps), lokal über den echten Index stoppen.
- **Abgelaufener Cache blockiert.** `lib/modul-cache.ts` liefert nach Ablauf den alten Stand und lädt im Hintergrund. Ein Loader mit eigener Abschrift des alten Musters wartet nach 300 s wieder auf GCS; seit 2026-09-24 nutzen alle Seiten-Loader den Baustein, `lib/perf-invarianten.test.ts` hält das fest.
- **Loader nacheinander.** Jedes `await` vor dem nächsten Loader addiert die Ladezeiten auf der kalten Instanz. Erkennungsmerkmal in `gcs-log.sh`: die `prozess`-Werte einer Anfrage sind gestaffelt (Gremium am 2026-10-02: 0,6 / 1,0 / 1,1 s, zusammen 2,54 s), statt gleichauf zu stehen. Abhilfe: alle Loader in ein `Promise.all`, dann zählt nur der größte (Gremium danach 2,0 s kalt, 94f8acd).
- **Eigene Instanz statt geteilter.** Der Kalttest misst die Vorlagen vor der Gremium-Seite. Bis 2026-09-29 traf die Gremium-Seite deren warme Instanz (0,4 s), seit 2026-09-30 eine eigene kalte (`prozess 0.6 s` in der ersten Ladezeile, während die Vorlage davor warm in 0,13 s kam). Ein Sprung im Kalttest ohne Code-Änderung an der Seite ist deshalb zuerst ein Blick auf `prozess`: steht er niedrig, misst der Test jetzt den echten Kaltweg.
- **Such-Dienst lädt die DB.** Die FTS5-DB (~1 GB) kommt beim Kaltstart aus GCS, gedeckelt bei ~65 MiB/s je Instanz; mehr CPU oder paralleler Download ändern daran nichts. Geladen wird deshalb die zstd-Kopie (~300 MiB). Steht im Cloud-Run-Log `komprimierte Kopie untauglich` oder fehlt `zstd` in der Zeile `search-db: … geladen in X s`, lädt er die volle DB und der Kaltstart kostet wieder ~15–20 s. Geweckt wird er schon beim HTML-Parsen von `/` (`lib/vorladen.ts`). Hintergrund in `docs/infra.md`, Abschnitt Such-Service.

## Referenzwerte

Live-Domain, Test-Identität, gemessen mit den Skripten oben. „kalt" = erste Anfrage nach frischem Deploy. Die Tabelle ist die Geschichte der Messrunden; die gültigen Budgets stehen allein in `frontend/perf-budgets.json`. Wer eine Zeit verbessert, trägt hier die Zeile ein und schreibt dort `referenz`, `commit` und bei Bedarf `budget_s` fort (~1,5–2× der neuen Referenz; darunter meldet der Kalttest Rauschen als Riss).

| Weg | 2026-09-24 vorher | 2026-09-24 nachher | Commit |
|---|---|---|---|
| Heute `/`, erstes Byte kalt / warm | 3,9 s / 1,2 s (dynamisch) | 0,4 s aus dem CDN | d0f90ed |
| Heute `/`, DOMContentLoaded | 1,0–3,9 s | 0,6 s | d0f90ed |
| Vorlage, erste Erzeugung auf kalter Instanz | 5–7 s | 2,2–2,9 s | 7df2061, 4b4dca5 |
| Vorlage, erste Erzeugung nach abgelaufenem Modul-Cache | ~2 s Nachladen blockierte | alter Stand sofort, Nachladen per `after()` | 3708a0c, 89ce360 |
| Vorlage, erste Erzeugung auf warmer Instanz | 0,4–1,3 s | 0,15–0,45 s | 7df2061 |
| Gremium-Seite kalt | 4,0 s | 1,7 s | 7df2061 |
| Mandatsträger: Person anklicken | – | 0,3–0,75 s | – |
| Explorer bis Trefferliste | 2,2 s | unverändert, nicht auffällig | – |
| Filter-Pille (Event-Dauer) | 16–24 ms | unverändert | – |
| Volltextsuche kalt, `/warmup` | 15–20 s (p90 der Nutzer-Suchen über 14 Tage: 10,7 s) | 4,6–6,8 s, und geweckt schon beim Laden von Heute | 295f838, c3f50af, 0409308 |
| Volltextsuche kalt, erste Suche ohne Warmup | 16,9 s | 5,8–7,0 s | c3f50af |
| Volltextsuche warm | 0,2–0,3 s | 0,14–0,3 s | – |
| Gremium-Seite kalt (2026-10-02, explorer.json 29 MB) | 2,54 s | 2,0 s | 94f8acd |
| Volltextsuche nach neuem Manifest (warme Instanz) | ~18 s für einen Nutzer je Append | alte DB bis zum Tausch, kein Warten | 295f838 |
