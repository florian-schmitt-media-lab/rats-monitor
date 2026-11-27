# Feedback-System (Modal + Übersicht)

> Lesen vor Arbeit am Feedback-Flow. Der öffentliche Explorer/PDF-Viewer braucht das nicht.

## Feedback-Übersicht (`/feedback`, passwortgeschützt)

Zentrale Sammelstelle für das über den „Feedback geben"-Button (s. „Feedback-Modal" unten)
gesendete Feedback — Nachricht, Absender, Screenshot (Thumbnail → Lightbox groß) und
der komplette Debug-Kontext (URL, teilbarer Filter-Link, aktive Filter, Trefferzahlen,
Browser, Breadcrumbs). Einzelne Einträge lassen sich hart löschen.

- **Auth:** `lib/auth.ts` (HMAC-Session-Cookie `rmfb_auth`,
  timing-safe Passwort-Check), `lib/rate-limit.ts` (In-Memory, 10/15 Min/IP),
  `app/api/auth/{login,logout}`, `app/login/page.tsx`. **`proxy.ts`** (Next-16-Proxy,
  Node-Runtime) schützt AUSSCHLIESSLICH `/feedback` + `/api/feedback-admin/*` — der
  öffentliche Explorer (`/`, `/pdf`, der Submit-Endpoint `POST /api/feedback`) bleibt
  offen. Kein Root-Redirect, kein Cron-Bypass.
- **Persistenz (privater Bucket):** ein Objekt pro Feedback — `feedback/<id>.json`
  (Datensatz) + optional `feedback/<id>.<ext>` (Screenshot-Bytes). Server-I/O in
  **`lib/feedback-store.ts`** (`@google-cloud/storage`, SA-Key aus `FEEDBACK_GCP_SA_KEY`,
  analog zu `s3util.py` im Pipeline-Repo). Die **reinen** Helfer (Key-Bauer, Record-Shape,
  `isValidFeedbackId` als Path-Traversal-Guard, Sortierung) liegen Vitest-getestet in
  **`lib/feedback-record.ts`**.
- **Schreiben:** `POST /api/feedback` (öffentlich, unverändert erreichbar) persistiert
  jetzt **zusätzlich** zur Resend-Mail — entkoppelte Failure-Domains (Speichern ⟂ Mail),
  Dedup vor beidem (Anti-Doppel-Submit), 500 nur wenn WEDER gespeichert NOCH gemailt.
- **Lesen/Löschen (geschützt):** `app/feedback/page.tsx` (Server-Component, lädt live via
  `listFeedback()`) → **`app/components/FeedbackAdminClient.tsx`** (Client: Löschen +
  Lightbox). `DELETE /api/feedback-admin/<id>` (hart löschen), `GET /api/feedback-admin/<id>/screenshot?ext=`
  **streamt** das Bild durch das Gate (keine Signed URLs, kein public Objekt). URL/shareUrl
  werden über `lib/safe-url.ts` (`safeHttpUrl`) gegen `javascript:`-Links abgesichert.
- **Behandelt-Status:** `PATCH /api/feedback-admin/<id>` mit `{handled}` setzt bzw. entfernt
  `handledAt` im Feedback-JSON (fehlt = offen, also auch jeder Alt-Eintrag). Das ist ein
  Schreiben auf einen gelesenen Stand, deshalb CAS per `ifGenerationMatch`
  (`setHandledInFile`): ein paralleler Klick oder ein Löschen dazwischen geht nicht verloren,
  ein gelöschtes Feedback entsteht nicht neu. Die Übersicht stellt behandelte per
  `sortOpenFirst` unter die offenen, ausgegraut und auf eine Zeile eingeklappt.

## Feedback-Modal

Redakteure können über den **„Feedback geben"-Button** im Header (neben „Technisches
Setup") Feedback schicken: Freitext + optional Name/E-Mail (wird als Reply-To gesetzt)
+ optional ein **annotierter Screenshot** der aktuellen Ansicht. Die Mail geht via
Resend an den Entwickler und enthält viel Debug-Kontext: aktuelle URL, teilbarer
Filter-Link, menschenlesbare Liste der aktiven Filter, Trefferzahlen, Browser-Infos
und die Breadcrumbs (letzte Klicks/Navigation).

- **Ablauf-Zustandsmaschine** in `app/components/FeedbackModal.tsx`: `form` → (Screenshot
  hinzufügen) → `capturing` [Modal ausgeblendet, Seite bedienbar — Nutzer scrollt/filtert]
  → (Ansicht aufnehmen) → `annotating` [`AnnotationCanvas`] → zurück zu `form`.
- **Screenshot** = aktueller Viewport, via `lib/screenshot.ts` (`html-to-image`,
  Viewport-Crop per transform + Downscale auf ≤2000px, WebP/JPEG). Elemente mit
  `data-screenshot-ignore` (die schwebende Aufnahme-Leiste) werden ausgefiltert.
  Achtung: ein geöffneter Inline-PDF-Viewer (cross-origin Canvas) kann die Aufnahme
  „tainten" → wird abgefangen und als freundlicher Hinweis gemeldet.
- **Annotation** (`app/components/AnnotationCanvas.tsx`) = handgeschriebener Canvas-Editor
  (Kasten, Pfeil, Kreis, Freihand, Text, Verschieben/Löschen, Farbwahl, Undo), portiert
  aus `v0-demo-arbeitsbeschreibung-generator`. Die **reine** Zeichen-/Geometrie-Logik
  liegt Vitest-getestet in `lib/annotate.ts`; die Filter-Zeilen in `lib/feedback-context.ts`
  (`describeFilters`, Schwester zu `url-state.ts`); die Mail-Vorlage in `lib/feedback-email.ts`.
- **API-Route** `app/api/feedback/route.ts` (Node): gehärtet wie `report-error` (Body-Cap
  4 MB für das Bild, Dedup, globales Rate-Limit, Input-Kappung, `apiServerError`-Catch),
  hängt den Screenshot als Resend-Attachment an, setzt Reply-To auf die (validierte) E-Mail.

## Zusammenfassungs-Regenerierungen im selben Store

Der „Erneut erstellen"-Button der Kurzzusammenfassungen (`/api/regenerate-summary`,
nur eingeloggte Google-Nutzer) protokolliert jeden Vorgang als **normalen
Feedback-Eintrag** im selben `feedback/`-Prefix — `type: "summary-regeneration"`,
`vorlageId`, `message` = alt/neu/Nutzer-Feedback als Textblöcke
(`summaryProtokoll` in `lib/feedback-record.ts`). Bewusst **kein**
Mailversand (Ablage in `/feedback` reicht) — deshalb ruft die
Route `saveFeedback()` direkt auf, nicht `POST /api/feedback`. Die Übersicht
zeigt solche Einträge mit Badge; Listen/Löschen funktionieren unverändert, weil
es normale `StoredFeedback`-Objekte sind.

**Zwei Typen, zwei Etiketten.** Dieselbe Route erzeugt seit dem On-Demand-Knopf
auch erstmalige Zusammenfassungen für Archiv-Vorlagen, die der stündliche Lauf
auslässt (s. [../../docs/zusammenfassungen.md](../../docs/zusammenfassungen.md)).
Die tragen `type: "summary-erstellung"` und im `message` nur den neuen Text: es
gibt weder eine Vorgängerfassung noch ein Feedback-Feld, und zwei leere Rubriken
wären Rauschen in einer Liste, die man durchsieht. Welcher Typ vorliegt,
entscheidet der Server aus dem Bestand (`summaryAnlass`), nicht der Client. Das
Badge kommt aus `FEEDBACK_TYPE_LABEL` — eine vollständige `Record`-Zuordnung
über die Typ-Union, damit ein dritter Typ nicht still als normales
Redakteur-Feedback durchrutscht.

## Kommunen-Wunsch aus dem Gebiets-Fenster (seit 2026-09-23)

Direkt unter den Gebiets-Reitern steht in **jedem** Reiter (erfasst wie
geplant) die Akzent-Leiste „Fehlt dir eine Kommune?" mit dem Knopf „Kommune
vorschlagen" (`app/components/KommuneWunsch.tsx`, Klassen `.kw-*`). Erst stand
er als unauffälliger Link unter der Kommunen-Liste; dort sah ihn niemand.
Freitext plus Häkchen „Gib mir Bescheid, wenn sie verfügbar sind", **Standard:
angehakt**. `POST /api/kommune-wunsch` mailt an `FEEDBACK_TO` und legt einen Eintrag `type: "kommune-wunsch"`
in `/feedback` ab; getrennte Failure-Domains wie beim Feedback. Vier Dinge, die
man dem Code nicht ansieht:

1. **Name und E-Mail kommen aus der Session, nie aus dem Body**, und nur bei
   gesetztem Häkchen. Ohne Häkchen fehlen beide Felder im Eintrag ganz, und
   die Mail nennt keinen Absender. Mit Häkchen ist die Adresse Reply-To: „ist
   jetzt drin" geht als Antwort auf die Mail.
2. **Benachrichtigt wird von Hand.** Die Liste der Wartenden ist `/feedback`,
   gefiltert nach dem Badge „Kommunen-Wunsch"; abgehakt wird dort mit
   „behandelt". Einen automatischen Versand beim Anschluss gibt es nicht.
3. **Bremsen:** 5 Wünsche pro Stunde und Person (`lib/nutzer-limit.ts`),
   derselbe Wunsch (Text, Häkchen, Reiter) binnen 30 s zählt einmal, Body
   16 KB, Text 2.000 Zeichen, nur `Content-Type: application/json` (ein
   Formular einer Nachbar-Subdomain kann das nicht schicken). Das Limit steht
   VOR dem Dedup. Ein Doppel bekommt nur „ok", wenn das Original schon
   angekommen ist; läuft es noch, gibt es 409 statt einer Zusage. Scheitert
   der Wunsch, wird der Dedup-Eintrag freigegeben: sonst bekäme der zweite
   Klick ein „ok" für einen verlorenen Wunsch.
   Fehlt `FEEDBACK_GCS_BUCKET` oder `RESEND_API_KEY`, zählt das als Ausfall
   dieses Wegs und wird gemeldet, statt still wegzufallen.
4. **Die Adresse in der Oberfläche trägt `PRIVAT`** (Session Replay),
   `lib/analytics/replay-privat.test.ts` hält das fest.

## Feedback zu einer Abo-Mail (seit 2026-10-09)

Jede Abo-Mail (Themen, Personen, Gremien/Sitzungen, auch die Testmail) trägt unten
den Knopf „Feedback zu dieser Mail geben". Er öffnet den Feedback-Dialog im
**Mail-Modus**, und das Feedback weiß danach, welche Mail gemeint war, an wen sie
ging und wie sie aussah.

1. **Kette:** `abo_mail.feedback_knopf` → `/api/klick` (gezählt als
   `abo_klick` mit `zielart: feedback`) → `/?feedback-mail=<token>` → Login, falls
   nötig (die Query reist mit) → `AppChrome` liest den Parameter per
   `window.location` (kein `useSearchParams` in der Schale, sonst CSR-Bailout aller
   Seiten), öffnet den Dialog und nimmt den Parameter per `replaceState` aus der
   Adresse. Ein leerer Parameter (Mail ohne Secret verschickt) öffnet den Dialog
   ohne Bezug.
2. **Das Token trägt nur die Mail-Id**, nie Adresse oder Inhalt
   (`analytics_pseudonym.mailfeedback_token`, Präfix `mailfb:`, Secret
   `ANALYTICS_PSEUDONYM_SECRET`, kein Ablauf). Golden-Vektor identisch in
   `test_analytics_pseudonym.py` und `lib/mail-feedback/bezug.test.ts`.
3. **Was die Mail war, steht im Abzug** `abos/mails/<mail_id>.json` im privaten
   Bucket (`mail_archiv.py`, Schema in `docs/gcs-layout.md`), geschrieben von
   `abo_mail.sende` nach erfolgreichem Versand. Den Bezug baut allein der Server
   (`lib/mail-feedback/bezug.ts`, `ermittleMailBezug`): Token prüfen, Abzug lesen,
   verdichten, dazu `angemeldetAls` aus der Session. Der Datensatz bekommt
   `type: "mail-feedback"` und `mail` (Betreff, Art, Takt, Versandzeit, Empfänger,
   Abos, Mail-Id); Name und Adresse kommen aus der Session, damit Reply-To greift.
   Ungültiges Token: normales Feedback ohne Bezug. Abzug fehlt: `mail.abzugFehlt`.
4. **Dialog im Mail-Modus:** Titel „Feedback zu dieser Mail", Betreff und Datum aus
   `GET /api/mail-feedback?t=` (gibt nur Betreff, Versandzeit, Art heraus), ohne
   Name-, Adress- und Bildschirmfoto-Feld. Schließen setzt auf den normalen Modus
   zurück.
5. **Mail ansehen:** `GET /api/feedback-admin/<feedback-id>/mail` liefert das HTML
   des Abzugs, adressiert über die Feedback-Id (nie über eine frei wählbare
   Mail-Id), hinter dem Passwort-Gate, mit CSP `sandbox`. Link steht in der
   Entwickler-Mail (Abschnitt „Abo-Mail") und auf `/feedback`.
6. **PostHog:** `mail_feedback` mit `schritt` geoeffnet/gesendet und `abo_art`;
   Kachel „Feedback zu Abo-Mails" in `posthog_dashboard.py`.
