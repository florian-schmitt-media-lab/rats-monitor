# Env-Vars (`.env.local`, gitignored — auf Vercel als Project Env Vars setzen)

> Lesen vor Arbeit an der Konfiguration, an einem Feature-Flag oder wenn ein
> Secret fehlt bzw. rotiert werden soll.

- `GCS_BUCKET=example-ratsmonitor-data` — Bucket mit den öffentlichen JSON-Indexen.
  **Keine Cloud-Credentials nötig** (public-read, HTTPS-GET).
- `GCS_PUBLIC_BASE` (optional) — überschreibt die Basis-URL
  (Default `https://storage.googleapis.com/<GCS_BUCKET>`).
- `OPENAI_API_KEY` — Pflicht für die **Zusammenfassungs-Regenerierung**
  (`/api/regenerate-summary`, „Erneut erstellen"-Button auf Karten mit
  Kurzzusammenfassung, nur für eingeloggte Google-Nutzer sichtbar). Prompt +
  Modell kommen NICHT aus dem Frontend, sondern aus dem von der Pipeline
  publizierten Artefakt `data/summary-prompt.json` (`lib/summary-prompt-data.ts`;
  Quelle `summary_prompt.py`/`openai_summary.py`, sofort publizieren:
  `build_summaries.py --publish-prompt`). Der Client schickt nur
  `{vorlageId, feedback?}`; alles Weitere leitet die Route aus den
  vertrauenswürdigen Indexen ab. Jede Regenerierung wird als Feedback-Eintrag
  (`type: "summary-regeneration"`, alt/neu/Feedback) im privaten Bucket
  protokolliert (sichtbar in `/feedback`, bewusst KEINE Mail) und pro Nutzer
  rate-limitiert (`lib/regenerate-rate-limit.ts`).
- `OPENAI_API_KEY_BACKUP` (optional, empfohlen) — **Ersatz-Key fürs transparente
  Failover.** `lib/openai-summary.ts` (`openAiKeys`/`generateSummary`) probiert
  `OPENAI_API_KEY` zuerst und schwenkt bei JEDEM Fehlschlag eines Keys
  (Transportfehler/Timeout ODER jeder Nicht-2xx-Status — Monatsbudget `429`,
  Widerruf/Sperre `401/403`, Serverfehler `5xx`, sogar `400`) still auf den
  nächsten Key. Erst wenn ALLE Keys scheitern, wirft die Route `OpenAIError`
  (→ Error-Report-Mail, `step:"openai"`). Ein 200 mit Content-Problem
  (`finish_reason`/Refusal) failovert bewusst NICHT. Fehler-Bodies werden vor
  dem Werfen/Mailen um key-förmige Zeichenketten bereinigt (`sk-***`), weil
  OpenAIs 401-Body ein maskiertes Key-Fragment zurück-echot. Fehlt die Var, läuft
  der Flow mit nur einem Key (kein Failover). **Auf Vercel für alle drei
  Environments gesetzt; Wert = Backup-Key.** Spiegelbild der
  Python-Seite (`openai_client.py`, geteilt von `openai_summary`/`openai_entities`).
- `SUMMARIES_GCP_SA_KEY` — base64-Service-Account-Key des **dedizierten
  Least-Privilege-SA** `ratsmonitor-summaries` (`objectAdmin` NUR auf dem
  public-read Daten-Bucket) für das **Schreiben** von `data/summaries.json`
  bei der Regenerierung (`lib/gcs-public-bucket.ts` + `lib/summaries-store.ts`,
  read-merge-write mit `ifGenerationMatch`-Precondition gegen den stündlichen
  Pipeline-Lauf). Reines Lesen bleibt ohne Credentials. Erst-Setup:
  `setup_summaries_gcp.sh` im Repo-Root; auf Vercel Pflicht (keine ADC).
- `EXPLORER_REVALIDATE` — ISR-Fenster in Sekunden (Default 300).
- `PERSONEN_LOCAL_DIR` (optional, nur Dev/Smoke) — liest die Personenprofile
  (`personen/<id>.json`, `personen-index.json`) aus einem **lokalen Ordner** statt
  aus GCS (`lib/personen-data.ts`). Erwartet den Ordner, der `personen/` enthält
  (Output von `build_personen_index.py --out <dir>`). Ungesetzt in Prod → GCS.
- `ENTITIES_LOCAL_DIR` (optional, nur Dev/Smoke) — liest das Themen-Register
  (`entities-index.json`, `entities-bydoc.json`, `entities/<id>.json`) aus einem
  **lokalen Ordner** statt aus GCS (`lib/entities-data.ts`). Erwartet den Ordner
  mit den drei Register-Artefakten (Output von `build_entities.py --local-out
  <dir>`); ein Fixture-Satz liegt gitignored unter `.entities-dev/`. Ungesetzt
  in Prod → GCS.
- `STORYALARM_LOCAL_DIR` (optional, nur Dev/Abnahme) — liest Index, Funde und
  Verweise des Storyalarms aus einem **lokalen Ordner** statt aus dem privaten
  Bucket (`lib/storyalarm-data.ts`) und legt den persönlichen Zustand dort unter
  `nutzer/` ab (`lib/storyalarm-nutzer-store.ts`), damit Testkonten nichts in den
  Bucket schreiben. Layout wie das Prefix `storyalarm/`, mit oder ohne diesen
  Ordner (`lib/storyalarm-lokal.ts`). Ungesetzt in Prod → privater Bucket.
- `THEMEN_UI` / `THEMEN_UI_EMAILS` (Feature-Flag, Default **versteckt**) — die
  sichtbaren **Einstiege** des Themen-Systems (Header-Nav „Themen",
  Themen-Chips auf den Explorer-Karten, Entity-Highlights beim normalen PDF-Aufruf)
  sind auf eine Beta begrenzt. Der Header-Nav-Eintrag „Mandatsträger" (`/personen`)
  ist seit 2026-07-10 **für alle sichtbar** (ungegatet). Die Regeln liegen rein/testbar in `lib/themen-flag.ts`
  (`themenUiGloballyOpen`, `emailOnBetaAllowlist`), das Einsammeln von Env + Session
  in `lib/themen-access.ts` (`themenUiUnlockedForRequest`). **Drei Wege, sonst versteckt:**
1. **localhost** (`NODE_ENV=development`) — immer offen, auch ohne Login.
2. `THEMEN_UI=1` — globale Freigabe für alle Besucher (der spätere Go-Live-Schalter).
3. Login mit einer Adresse aus `THEMEN_UI_EMAILS` (komma-separiert, aktuell
   `admin@example.org,a.muster@redaktion.example`) — serverseitig gegen das
   `rm_user`-Cookie geprüft.

   Bewusst **nicht** an `AUTH_ALLOWED_DOMAINS` gekoppelt: dort darf sich die ganze
   `redaktion.example`-Domain einloggen, die Themen-Beta ist auf einzelne Adressen eng.
   `/themen`+`/themen/[id]`, `/personen` sowie `&entity=`-Deep-Links bleiben für
   alle per Direkt-URL erreichbar — versteckt ist nur der Einstieg. Ein Deep-Link
   zählt aber nur mit einer Entity-Id, die **wirklich im Dokument vorkommt**
   (`entityInDoc`); `isValidEntityId` prüft nur das Format, ein geratenes
   `&entity=e-000000000000` würde die Highlights sonst für jeden freischalten.

**Die Freigabe wird seit 2026-08-11 im CLIENT ausgewertet, nicht mehr in
`app/explorer/page.tsx`.** Sie hängt am `rm_user`-Cookie, und ein `cookies()`
irgendwo im Render-Baum macht die ganze Route dynamisch — genau das hielt
`/explorer` von ISR ab und ließ es seine ~10 MB pro Request neu rendern.
Jetzt liefert **`/api/auth/me`** die zwei Booleans mit (ein Route-Handler ist
ohnehin dynamisch, und `AppChrome` holt ihn schon genau einmal pro
Seitenaufruf — kein zusätzlicher Roundtrip). Von dort kommen sie über
`useAppChrome()` als `themenUi` / `promptLoopUi` / `promptLoopUrl` in die
Ansicht.

Zwei Folgen, die man kennen muss:
1. **Die Themen-Chips liegen jetzt für JEDEN im Payload** (`page.tsx` lädt
   `entities-bydoc.json` immer; eine vorgerenderte Seite kennt den Betrachter
   nicht). Gemessener Preis: ~66 KB auf 8 MB. **Ob sie ANGEZEIGT werden,
   entscheidet allein die `themenUi`-Bedingung am Kartenaufruf in
   `explorer-client.tsx`.** Wer die entfernt, schaltet die Themen-Beta
   versehentlich für alle frei. Das Gate ist reine UI-Sichtbarkeit (die
   `/themen`-Seiten sind ohnehin per Direkt-URL offen), also kein Datenleck —
   aber eine unbeabsichtigte Freigabe.
2. **Die Einstiege erscheinen erst nach der `/api/auth/me`-Antwort**, nicht
   schon im Server-HTML — dasselbe Verhalten wie der Anmeldezustand in der
   Kopfleiste. Startwert ist `false`, damit nichts kurz aufblitzt und wieder
   verschwindet.

- `PROMPT_LOOP_UI` / `PROMPT_LOOP_EMAILS` / `PROMPT_LOOP_URL` (Feature-Flag,
  Default **versteckt**) — der Header-Button „Prompt Optimization Loop" öffnet
  das externe Prompt-Optimization-Loop-Tool (`PROMPT_LOOP_URL`, Route
  `/ratsmonitor`) in einem neuen Tab. Gleiches Drei-Wege-Muster wie `THEMEN_UI`:
  localhost immer, `PROMPT_LOOP_UI=1` global, oder Login mit einer Adresse aus
  `PROMPT_LOOP_EMAILS` (komma-separiert). Das Gate (`lib/prompt-loop-access.ts`,
  `promptLoopUnlockedForRequest`) **wiederverwendet** die reinen, in
  `themen-flag.test.ts` getesteten Regeln aus `lib/themen-flag.ts` — keine Kopie.
  Bewusst **eigene** Env-Vars statt `THEMEN_UI_EMAILS`, damit die beiden Betas
  unabhängig schaltbar bleiben. Ohne `PROMPT_LOOP_URL` erscheint der Button
  nicht, auch bei Freigabe.

- `NEXT_PUBLIC_ABO_SERVICE_URL` — Basis-URL des Abo-Dienstes, direkt aus dem Browser
  gerufen; dazu `ABO_AUTH_SECRET` für das HMAC-Token. Beides in
  [themen-monitoring.md](themen-monitoring.md).
- `NEXT_PUBLIC_POSTHOG_KEY` — Projekt-Key (`phc_…`) für das PostHog-Browser-Skript,
  nur Production, Typ „Config" (öffentlich, wird inlined). Ohne ihn startet das
  Skript nie. Derselbe Key steht als `POSTHOG_PROJECT_KEY` am Cloud-Run-Job
  `ratsmonitor-posthog`.
- `NEXT_PUBLIC_SEARCH_URL` — Such-Service `ratsmonitor-search`, s.
  [pdf-und-suche.md](pdf-und-suche.md).
- `REVALIDATE_SECRET` — Schutz für `/api/revalidate`.
- `APP_BASE_URL` (optional) — Basis des Links „Mail ansehen" in der Feedback-Mail;
  ohne sie die Produktionsdomain. Bewusst nicht der Host der Anfrage (Host-Header-Injection).
- `FEEDBACK_FROM` / `FEEDBACK_TO` — Absender/Empfänger der Redakteur-Feedback-Mails
  (s. [feedback.md](feedback.md)). `FEEDBACK_TO` darf **mehrere Empfänger** tragen
  (komma-separiert, `lib/mail-recipients.ts`); auf Vercel-Production seit 2026-10-12
  `absender@example.org,a.muster@redaktion.example`. Fällt ohne Wert auf
  `ERROR_REPORT_TO` zurück, `FEEDBACK_FROM` per Default
  `feedback@example.org`. Nutzt denselben `RESEND_API_KEY` wie das
  Error-Reporting.
- `FEEDBACK_GCS_BUCKET` — **privater** Bucket (`example-ratsmonitor-private`, getrennt
  vom public-read Daten-Bucket) für die persistierten Feedbacks (s. [feedback.md](feedback.md)).
- `GCP_PROJECT` / `FEEDBACK_GCP_SA_KEY` — GCP-Projekt + base64-Service-Account-Key eines
  **dedizierten Least-Privilege-SA** (`ratsmonitor-feedback`, `objectAdmin` NUR auf
  dem Feedback-Bucket) für server-seitiges Lesen/Schreiben/Löschen. Auf Vercel Pflicht
  (keine ADC wie auf Cloud Run). Erst-Setup: `setup_feedback_gcp.sh` im Repo-Root.

- `AUTH_PASSWORD` — Passwort-Gate für `/feedback` und `/statistik` (das zweite von
  zwei Schlössern, Ablauf s. [zugang-und-login.md](zugang-und-login.md)).
  **In `.env.local` wegen des `#` im Passwort in Anführungszeichen setzen** (dotenv
  schneidet unquotierte Werte am `#` ab); auf Vercel roh (kein dotenv).
- Error-Reporting-Env (`RESEND_API_KEY`, `ERROR_REPORT_FROM/TO`, `NEXT_PUBLIC_APP_NAME`)
  s. [error-reporting.md](error-reporting.md).

### Google-Login (SSO) + Nutzer-Einstellungen

Seit 2026-08-11 ist die App **komplett anmeldepflichtig**, der Explorer ist nicht
mehr öffentlich (Details in [zugang-und-login.md](zugang-und-login.md)). Diese Stelle
beschrieb den Login bis zum 08.09.2026 noch als optional und nur fürs Speichern der
ausgeblendeten Kommunen zuständig — das galt vor dem Login-Zwang:
- `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` — OAuth-Web-Client
  (GCP-Projekt `example-gcp-project`, Console). Redirect-URIs:
  `…/api/auth/google/callback` (Prod-Domain + `localhost:3106`).
- `USER_SESSION_SECRET` — HMAC-Schlüssel für das `rm_user`-Session-Cookie
  (`lib/user-session.ts`). Zufalls-String, getrennt vom Feedback-Gate.
  Drehen nur mit `bash scripts/session_secret_drehen.sh --ja` (Repo-Root): derselbe Wert
  muss auf Vercel, in `.env.local` und im Secret Manager (Kalttest) stehen, und
  Vercel gibt ihn nie wieder heraus („sensitive"). Meldet alle Nutzer ab.
- `ZUGANG_ADMIN_EMAILS` — komma-separiert, wer Freischalt-Links aus der Mail zu einem abgewiesenen Login bestätigen darf.
  Die Mail selbst geht an `ERROR_REPORT_TO`, Links aus `APP_BASE_URL`
  ([zugang-und-login.md](zugang-und-login.md) § Abgewiesener Login). Die feste
  Liste `ZUGANG_ADMINS` im Code ist leer, ohne Env darf niemand freischalten.
- `ZUGANG_KONTAKT_EMAIL` (optional) — Kontaktadresse, die `/anmelden?abgelehnt=1`
  nennt; ohne sie steht der Satz ohne Adresse da.
- `AUTH_ALLOWED_DOMAINS` (z.B. `redaktion.example`) + `AUTH_ALLOWED_EMAILS`
  (z.B. `admin@example.org`) — Zugangs-Allowlist (`lib/auth-allowlist.ts`),
  serverseitig geprüft. Domain-Match ist exakt (kein Suffix), E-Mail-Match voll.
  Die feste Liste `LOGIN_DOMAINS` im Code ist leer, die Env ist also die ganze
  Allowlist; s. [zugang-und-login.md](zugang-und-login.md) § Allowlist.
