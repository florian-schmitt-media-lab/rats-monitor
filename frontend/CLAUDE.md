# Ratsmonitor-Frontend

## Worum es geht

Die Web-App des Ratsmonitors: Redakteurinnen und Redakteure einer Lokalredaktion
finden hier Vorlagen, Protokolle und Sitzungen aus den Ratsinformationssystemen ihres
Gebiets, verfolgen Themen, Gremien und Personen per Abo und lesen
Kurzzusammenfassungen. Die Pipeline dahinter beschreibt [../CLAUDE.md](../CLAUDE.md).

## Technik

Next.js 16, App Router, TypeScript, pnpm. **Kein Tailwind** — das Design liegt als
handgeschriebenes CSS in `app/globals.css`.

**Vorlagen-Explorer (Web).** Zeigt die Vorlagen aus den kommunalen
Ratsinformationssystemen durchsuch- und filterbar an und liest die Daten zur
**Laufzeit aus Google Cloud Storage**, sodass neue Dokumente des stündlichen Laufs
ohne Re-Deploy erscheinen. Seit 2026-08-11 **komplett
anmeldepflichtig** (Google-Login, s. `proxy.ts`). In den Daten-Bucket schreibt diese
App genau eines: `data/summaries.json` bei der Zusammenfassungs-Regenerierung. Alles
Nutzerbezogene (Feedback, Profil, Analytics-Journal, Protokoll) geht in den privaten
Bucket.

## Entwicklungsworkflow

- **Neue Features immer test-first** (Red-Green-Refactor, Pflicht).
- **Tests:** `pnpm test` (Vitest). Reine Logik gehört in ein `lib/`-Modul mit
  eigenem Test, nicht in die Komponente.
- **Lokal starten:** `pnpm install && pnpm dev` (Dev) bzw. `pnpm build && pnpm start`
  (Prod-Test). Native Build-Scripts (sharp) ggf. einmalig mit
  `pnpm approve-builds --all` erlauben.
- **Abnahme auf `localhost`, wo die Plattform keine Rolle spielt** — UI,
  Texte, Darstellung, Logik über den Daten (lokal liest dieselben GCS-Daten).
  **Auf der Live-Seite** (`https://ratsmonitor.example.org`; pushen,
  Deploy abwarten, dort prüfen), wo Vercel das Verhalten bestimmt: Ladezeit,
  Caching/ISR, Kaltstart, Antwortgrößen, Header, Prod-Env-Variablen und alles
  mit echter Domain (Login-Weiterleitung, OAuth, Cookies). Lokal fehlen CDN und
  kalte Instanzen. Den Login simuliert `scripts/abnahme-cookie.mjs` für beide
  Orte; lokal wörtlich `localhost`, nicht `127.0.0.1`:
  [docs/zugang-und-login.md](docs/zugang-und-login.md).
- **`pnpm dev` lauscht nur auf 127.0.0.1**, und auf `localhost:3106` fällt dort das
  App-Passwort (`/feedback`, `/statistik`) weg (Dev-Bypass, `lib/dev-bypass.ts`); der
  Google-Login bleibt Pflicht. Passwort-Seite testen: `AUTH_DEV_BYPASS=off pnpm dev`.

## Error Reporting — PFLICHT bei jedem neuen Feature

Diese App hat End-to-End-Fehler-Reporting (`lib/error-reporting/`,
Hintergrund in [docs/error-reporting.md](docs/error-reporting.md)). **Jeder neue Flow muss abgedeckt sein** — beim
Bauen aktiv mitziehen, nicht nachträglich:

- **Neue API-Route / Route-Handler:** catch-Block UND jeden inline-500 mit
  `apiServerError(err, request, { route, custom_context })` wrappen. Ohne Throw
  sieht `instrumentation.ts` den Fehler nicht.
- **Wichtige User-Aktionen** (PDF öffnen, Filter, Popover…): vorab
  `addBreadcrumb('action', 'beschreibung', { daten })` — landet in der nächsten
  Debug-Mail.
- **Client-`fetch`-Flow mit sichtbarem Feedback** (nur mit Admin-UI):
  `toastReportError(err, { action, userMessage, custom_context })` statt nacktem
  Toast.
- **Silent fallback** (bewusst kein UI-Feedback): `reportError(err, ctx)` direkt
  aufrufen.
- **Harte Regel:** niemals `.catch(() => {})` und niemals `} catch { /* ignore */ }`
  — **entweder reporten oder bubbeln lassen.**
- Bei größerem neuem Flow die Abdeckung gegen
  [docs/error-reporting.md](docs/error-reporting.md) prüfen.

## Nutzungs-Analyse — PFLICHT bei jeder UI-Änderung

Jede Änderung an der Oberfläche zieht PostHog im selben Zug nach, ohne Rückfrage:
ausgewertet wird nur dort (`/statistik` wird abgeschaltet), und was beim Bau
nicht gemeldet wird, ist rückwirkend verloren.

- **Neue Aktion** (Knopf, Filter, Kachel, Umschalter, Kopieren, Export): ein
  Melder in `lib/analytics/` (`call-sites.ts` oder ein eigenes `*-meldung.ts`)
  plus Eintrag in `FEATURE_REGISTRY`; bei `arbeit: true` auch in
  `analytics_hogql.ARBEIT_FEATURES`. Gemeldet wird nach dem Erfolg, das Detail
  trägt nur Enums und Slugs.
- **Neuer Bereich** (Seite, Abo-Art, Mail): eine Kachel in
  `posthog_dashboard.py`, die seine Ereignisse aufschlüsselt, danach das Skript
  laufen lassen. Was serverseitig entsteht (Protokoll, Versand, Mail-Klick),
  braucht seinen Weg in `analytics_posthog.py`.
- **Bewusst kein Ereignis** (bloßes Auf- und Zuklappen, eine Hülle, deren
  Aufrufer meldet): die Datei trägt oben `// analytics: <Grund>`.
- **Fertig** ist es, wenn jede neue Interaktion im Diff ein Ereignis hat oder
  einen Grund-Kommentar, und `pnpm exec vitest run lib/analytics` grün ist
  (Abdeckungs-Scan, Gegenrichtung der Registry, Parität mit Python). Vergisst
  ein Auftrag die Analyse, erinnert der Stop-Hook `analyse-erinnerung` einmal.

Rezept und Regeln: [docs/analytics.md](docs/analytics.md) § „Ein neues Feature
instrumentieren".

## Regeln, die überall gelten

- **Fachlogik über die Daten liegt in Python, nicht im Frontend.** Was ein Amt ist,
  welche Partei zählt, welche Kommune ein Gremium hat, welches Dokument ein Abo
  trifft: das entscheidet die Pipeline bzw. der Abo-Dienst, das Frontend rendert,
  was dasteht — sonst driften die Ausgabewege auseinander (eine Regel, mehrere
  Ansichten). Was trotzdem hier liegen muss — Namensvarianten-Matching
  (`lib/gremien`), Gebiet, und alles, was vom heutigen Datum abhängt
  (`lib/beschluss-status.ts`: „noch nicht beraten" entsteht bewusst im Frontend,
  in Python wäre es morgens bis zu 14 h falsch) — gehört in ein `lib/`-Modul mit
  Test, nie in eine Ansicht.

- **Die großen Indexe bleiben auf dem Server.** Der Explorer-Bestand geht je
  Gebiet in Teilen (`/api/explorer-aktuell/[gebiet]/[teil]`) an jeden Besucher
  des Explorers — nur sein Gebiet; das ist die erklärte Skalierungswand. Eine
  vorgerenderte Antwort über 19,07 MiB weist Vercel beim Deploy ab — Großes
  gehört deshalb in Teile, nie in die Props einer ISR-Seite
  ([docs/daten-und-caching.md](docs/daten-und-caching.md)). Eine Detailseite bekommt ihre eigenen Treffer, nie den Index,
  und `personen-index.json` wird über eine Route zugeschnitten statt verschickt.
  Eine `Map` überlebt die RSC-Grenze nicht — Arrays bzw. schlichte Objekte
  übergeben.

- **Der `fetch` in den GCS-Loadern bleibt NACKT.** Ein `cache:"no-store"` (oder
  überhaupt ein zweites fetch-Argument) nimmt den Explorer-Teilen und den
  ISR-Seiten still das Vorrendern — alles funktioniert weiter, nur dreimal so
  langsam.
  `lib/loader-statisch.test.ts` hält das für alle sieben Loader fest.

- **Bei Mehrdeutigkeit kein Treffer.** Zwei Sitzungen desselben Gremiums am selben
  Tag, zwei gleichnamige Gremien in einem Amtsportal: dann lieber kein Link als der
  falsche. Eine falsche Zuordnung sieht richtig aus, eine fehlende sieht man.

- **Nichts still abschneiden und nichts still danebenliegen.** Eine gekappte Liste
  sagt, dass sie gekappt ist; eine Heuristik sagt, dass sie eine ist; fehlt eine
  Angabe, bleibt sie weg statt geraten zu werden.

- **`proxy.ts` ist der EINZIGE Zugangs-Prüfort.** Der Matcher matcht alles und
  nimmt nur aus, was der Browser vor einer Session braucht — eine neue Route ist
  damit von selbst geschützt. Wer eine neue Dateiart nach `public/` legt, ergänzt
  ihre Endung dort.

- **Eine neue Seite braucht ihren Eintrag in `lib/navigation.ts`** (`NAV_BEREICHE`
  bzw. `NEBENPFADE`), sonst verliert die Kopfleiste dort die Markierung —
  `istAktiv` vergleicht ausdrücklich kein Präfix. Die Kopfleiste selbst bekommt sie
  von allein (`zeigtKopfleiste` ist eine Ausschlussliste).

- **Ein neuer Filter-Parameter gehört in `lib/url-state.ts`** — die Umleitung der
  Alt-Links auf `/explorer` leitet sich daraus ab und zieht dann automatisch nach.

- **`prefetch={false}` an Links in langen Listen.** Der Explorer zeigt bis zu 400
  Karten; ohne die Bremse löst reines Scrollen hunderte RSC-Anfragen aus.

- **Eine Seite mit dynamischem Segment ist erst mit `generateStaticParams`
  (leeres Array genügt) ISR** — `revalidate` allein baut sie als dynamische
  Route, die jede kalte Instanz sekundenlang rendert.
  Eine neue solche Seite gehört in `lib/detailseiten.ts`: daraus prüft der
  Test die Exporte, und `/api/revalidate` bricht ihren Cache.

- **`pnpm build` ist Vitest → `next build` → Routen-Wächter**, auch auf Vercel;
  ein roter Test oder eine still dynamische Seite bricht den Deploy ab, das alte
  Deployment bleibt live. Eine Seite, die bewusst je Aufruf rendert, trägt ihren
  Grund in `lib/routen-erwartung.ts` (`ERLAUBT_DYNAMISCH`). Nur Next bauen:
  `pnpm build:nur-next`. Ladezeit-Budgets: `perf-budgets.json` (täglicher
  Kalttest, Skill `kaltstart-messen`).

- **Jede „jetzt"-Angabe auf einer ISR-Seite friert sonst ein.** Der Server liefert
  den Startwert, der Client zieht nach dem Mount nach.

- **Was erst nach dem Mount oder dem Login-Check erscheint, hält vorher seinen
  Platz:** ein unsichtbarer Zwilling gleicher Höhe (`.platz-halter`). Hängt die
  Höhe an gemerktem Browser-Zustand, setzt ein Head-Script ihn vor dem ersten
  Paint (`lib/heute-kopf.ts`). Sonst springt die Seite (Layout Shift). Echte Werte:
  PostHog `$web_vitals`, `$web_vitals_CLS_value`; CLS sammelt sich ab dem ersten
  Laden über Seitenwechsel hinweg, die verursachende Seite nennt
  `$web_vitals_CLS_event.navigationURL`, nicht `route`.

- **Die Kopfleiste klebt, ihre Höhe steht als `--kopf-hoehe` auf `:root`.** Jede
  weitere sticky-Ebene rechnet ihren Abstand darauf auf; wer die Leiste umbaut,
  ändert nur die Variable.

- **Die Seite läuft auf `zoom` (`--zoom`, je nach Textgröße 1 bis 1,45).**
  Schwellen der Kopfleiste stehen als `@container kopf`, Höhen aus `vh` werden
  durch `var(--zoom)` geteilt. `lib/textgroesse-css.test.ts` hält das fest,
  Hintergrund in [docs/seiten-und-navigation.md](docs/seiten-und-navigation.md).

- **Im CSS kommen nur die ROLLEN-Tokens vor** (`--bg`, `--panel`, `--accent`,
  `--signal`, …), nie die Markenwerte `--marke-*` — ein Rebrand tauscht dann nur die
  erste Schicht. Rot ist **ausschließlich** Signalfarbe.

- **In `font-variation-settings` steht NUR `opsz`, nie `wght`.** Die Eigenschaft
  wird vererbt und schlägt `font-weight`: ein `"wght" 400` am `body` macht JEDES
  `font-weight` im Frontend wirkungslos. Gewicht setzt immer `font-weight`, nur auf
  die freigegebenen Schnitte 400/500/600/700/900; Hervorhebung im Fließtext ist
  **700**. `lib/typografie-css.test.ts` hält beides fest.

- **Namensraum-Falle:** Personen-Index und Themen-Register führen Kommunen als reine
  NAMEN (`"Gemeinde Berge"`), das Gebiet als Facetten (`"Samtgemeinde Fürstenau"`). Jeder
  Name muss durch `stadtFacetForName` / `memberFacetForName` (`lib/filter-sort.ts`),
  sonst filtert das Gebiet dort still ins Leere.

## Deploy — NUR über Git-Integration

Vercel-Projekt **`rats-monitor-web`**,
**Root Directory = `frontend`**, Prod-Domain
`ratsmonitor.example.org`. Deploy läuft **ausschließlich über
die Git-Integration**: `git push origin main` → automatischer Production-Build.
Preview-Deploys entstehen aus Branch-Pushes/PRs. Verifizieren: `vercel ls` /
`vercel inspect <url>` (Link liegt in `frontend/.vercel`).

**Funktions-Region ist `fra1`** (`vercel.json`, seit 2026-09-24; vorher der
Vercel-Default `iad1`). Die Loader ziehen je kalter Instanz ~50 MB Index aus
GCS `europe-west3`, und die Redaktion sitzt in Deutschland: in Washington lief
jede ungecachte Seite zweimal über den Atlantik. Nicht zurückdrehen, ohne das
nachzumessen (`.claude/skills/kaltstart-messen`).

**NIEMALS `vercel --prod` / `vercel deploy` aus dem CLI ausführen** — weder aus dem
Repo-Root noch aus `frontend/`:

- Aus dem Repo-Root legt die CLI ein **separates Junk-Projekt** `rats-monitor`
  an und versucht, das Root-Verzeichnis zu bauen → erkennt `search_service.py`
  (Flask) und **scheitert** („No Flask entrypoint found"). Das Junk-Projekt hängt
  zudem am selben Repo und würde bei jedem Push weiter fehlschlagen (Fehler-Mails).
- Aus `frontend/` scheitert die CLI an `frontend/frontend` (Root-Directory
  `frontend` wird auf die schon-in-`frontend`-liegende Link-Datei erneut angewandt).

`vercel env …` und `vercel ls`/`inspect` (kein Build) sind unkritisch und gehen aus
`frontend/`. Prod-Build ohne Code-Änderung anstoßen: `git commit --allow-empty` +
push, oder `vercel redeploy <prod-deployment-url>`.

## Ausgelagerte Referenz-Docs

| read | when |
|---|---|
| [docs/seiten-und-navigation.md](docs/seiten-und-navigation.md) | Seite, Kopfleiste, Karte, Menü „Ansicht“ (Textgröße, Farbschema) oder ein Link zwischen zwei Ansichten wird angefasst |
| [docs/daten-und-caching.md](docs/daten-und-caching.md) | GCS-Loader, Explorer-Rendering, Caching/ISR — oder ein neues Feld soll in einen der großen Indexe |
| [docs/gebiet-und-kommunen.md](docs/gebiet-und-kommunen.md) | Gebiets-Filter, Kommunen-Zahlen, Aufschlüsselung von Ämtern und Samtgemeinden, Gebiets-Modal |
| [docs/pdf-und-suche.md](docs/pdf-und-suche.md) | PDF-Viewer, Highlighting oder Volltextsuche |
| [docs/themen-monitoring.md](docs/themen-monitoring.md) | „Meine Themen", Personen-Abos oder der Draht zum Abo-Dienst |
| [docs/zugang-und-login.md](docs/zugang-und-login.md) | `proxy.ts`, Google-Login, neue Route mit Zugangsfrage, Abnahme gegen die Produktionsdomain |
| [docs/env-vars.md](docs/env-vars.md) | Konfiguration, Feature-Flag, fehlendes oder zu rotierendes Secret |
| [docs/analytics.md](docs/analytics.md) | Nutzungs-Analyse: neues Feature instrumentieren, Journal, Rollup, `/statistik` |
| [docs/error-reporting.md](docs/error-reporting.md) | Setup-Hintergrund des Fehler-Reportings (4 Säulen, Env-Vars, verdrahtete Stellen) |
| [docs/feedback.md](docs/feedback.md) | Feedback-Modal (Screenshot/Annotation), der Feedback-Knopf der Abo-Mails oder die Übersicht unter `/feedback` |
| [docs/marke-und-css.md](docs/marke-und-css.md) | Styling in dieser App: Token-Schichten, Rundungen, `next/font`, Schriftgewichte |
| [../CLAUDE.md](../CLAUDE.md) | die Pipeline dahinter: wer die Indexe schreibt und warum sie so aussehen |

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

<!-- END:nextjs-agent-rules -->
