# Zugang, Login und Passwort-Gates

> Lesen vor Arbeit an `proxy.ts`, am Google-Login, an einer neuen Route mit
> Zugangsfrage oder bevor eine Abnahme gegen die Produktionsdomain laufen soll.

Seit 2026-08-11 ist die App **komplett anmeldepflichtig** (Google-Login).

## `proxy.ts` ist der EINZIGE Zugangs-Prüfort

Der Matcher matcht ALLES und nimmt nur aus, was der Browser vor einer Session
braucht (Next-Assets, Favicon, die statischen Dateien aus `public/`) plus
`/anmelden`, `/api/auth/*` und `/api/report-error`.

Bewusst so herum: eine Prüfung je Seite vergisst irgendwann eine Seite, dieser
Matcher schützt eine neue Route von selbst.

**Die `public/`-Ausnahme zählt die erlaubten Endungen AUF** (seit 2026-08-12).
Vorher stand dort „irgendeine Dateiendung", und die Annahme „App-Routen haben
keine Endung" war falsch: Detailseiten tragen die Quell-Kennung im Pfad, und die
enthält oft einen Punkt (bei manchen RIS jede Vorlage, z.B. `musterstadt:DS.2026.041`).
`/vorlage/musterstadt/DS.2026.041` und `/sitzung/musterstadt/SI.2026.007` liefen damit
**ohne Login** durch — ausgerechnet die URLs, die in den Abo-Benachrichtigungen
stehen. Wer eine neue Dateiart nach `public/` legt, ergänzt ihre Endung dort.

Weitere Regeln des Proxys:

- Seiten werden auf `/anmelden?next=<pfad+query>` umgeleitet, **mit** Query — in
  Feedback-Mails und Lesezeichen stehen gefilterte Explorer- und PDF-Links.
- `/api/*` bekommt 401-JSON.
- Das Ziel reist im OAuth-`state` mit und wird auf BEIDEN Seiten validiert
  (`lib/login-ziel.ts`).
- Ohne `USER_SESSION_SECRET` greift der Zwang nicht. Notbremse gegen eine
  Fehlkonfiguration, die sonst die ganze App sperrte.
- Die Cookie-Prüfung nutzt **`lib/user-session-core.ts`** (reine Krypto);
  `lib/user-session.ts` (mit `next/headers`) gehört nicht in den Proxy.

**Jede Abweisung trägt `Cache-Control: no-store`.** `headers()` in
`next.config.ts` kennt den Statuscode nicht, die `max-age=300`-Regel des
Explorer-Warmlaufs klebte also auch an der 307 auf `/anmelden`, und der
`_rsc`-Wert ist für alle Nutzer derselbe. Ein geteilter Cache (Firmen-Proxy)
hätte diese Umleitung fünf Minuten lang auch Angemeldeten vorgesetzt; ein
`Vary: Cookie` trägt sie nicht. Die Abweisung sagt jetzt selbst, was für sie
gilt — das schützt auch jede künftige Header-Regel. Als zweite Schicht verlangt
die Regel zusätzlich das `rm_user`-Cookie, sodass die anonyme Antwort gar nicht
erst cachebar ist. Gemessen nach dem Fix: RSC mit Session `public, max-age=300`,
ohne Session 307 mit `no-store`, `/api/*` 401 mit `no-store`, HTML-Dokument
unverändert. Tests: `lib/analytics/proxy-offen.test.ts`.

**Was NICHT über den Proxy läuft, bleibt technisch öffentlich:** Such-Service,
Abo-Dienst, die public-read GCS-JSONs und die PDFs. Öffentliche Ratsdokumente,
bewusst offen; der Abo-Dienst wird separat gehärtet (Token, s.
[themen-monitoring.md](themen-monitoring.md)).

`/api/revalidate` liegt seit dem Login-Zwang ebenfalls hinter dem Proxy — mit
einer Falle für den Tag, an dem der Webhook verdrahtet wird, s.
[daten-und-caching.md](daten-und-caching.md).


**Einzige Ausnahme vor dem Gate: `/kanal/*`** (seit 2026-09-23), der Reverse-Proxy
des PostHog-Skripts. `proxy.ts` schreibt ihn vor beiden Schlössern auf PostHog um,
entfernt dabei das Cookie und hat dafür einen eigenen Matcher-Eintrag (sonst liefen
`.js`-Dateien am Proxy vorbei). Warum und wie: `analytics.md` § PostHog-Browser-Skript.
## Abnahme im Browser

UI und Inhalt werden auf **localhost** abgenommen (dieselben GCS-Daten),
alles, was Vercel prägt, auf der **Live-Domain** — welche Fälle das sind,
steht in frontend/CLAUDE.md. CDN, ISR-Cache und kalte Instanzen gibt es nur in
Produktion: am 2026-09-24 lief eine Vorlagen-Seite lokal flott und live 8 s,
weil sie dort ohne Cache auf kalten Instanzen renderte. Der Google-Login ist interaktiv
(Kontoauswahl, ggf. zweiter Faktor), für beide Orte gilt deshalb das Cookie-Rezept
unten.

**Der Login-Zwang greift auf localhost aber MIT** (hier stand bis 2026-08-13 das
Gegenteil, und eine Abnahme lief prompt gegen `/anmelden`): `proxy.ts` kennt
keine localhost-Ausnahme, es zählt allein `USER_SESSION_SECRET` — und das steht
in `.env.local`. Der Weg für eine Abnahme ist deshalb, mit demselben Secret ein
`rm_user`-Cookie zu signieren (`lib/user-session-core.ts`) und es der
Browser-Sitzung mitzugeben. Die Variable aus `.env.local` zu löschen wäre der
falsche Weg: das prüfte eine App, die es in Produktion nicht gibt.

**Rezept (seit 2026-09-23 ein Skript):** Der Dev-Server läuft auf `localhost:3106`
(vorher `lsof -nP -iTCP:3106 -sTCP:LISTEN`, keinen zweiten starten). Dann:

```
cd frontend
TOKEN=$(node scripts/abnahme-cookie.mjs)            # Default abnahme-claude@redaktion.example
agent-browser --session <eigene-session> open http://localhost:3106/anmelden
agent-browser --session <eigene-session> cookies set rm_user "$TOKEN" --url http://localhost:3106 --httpOnly
agent-browser --session <eigene-session> open http://localhost:3106/vorlage/<slug>/<id>
```

Eine **eigene Test-Identität** statt einer echten Adresse: Gebiet, Textgröße und
Themen hängen am Profil der Adresse, eine Abnahme würde sonst deren Einstellungen
umstellen. Eine **eigene agent-browser-Session** je Sitzung: in einer geteilten
Session setzt eine andere Abnahme localStorage (Zoom, Farbschema) mit.

**Was das Cookie kann und was nicht** (gemessen 2026-09-23):
- Das Cookie ist nur so stark wie das Secret: `proxy.ts` fragt Google nicht bei
  jedem Aufruf, es prüft Signatur, Alter (30 Tage) **und seit 2026-09-23 die
  Allowlist** (`verifyAllowedSession` in `lib/user-session-core.ts`, dieselben
  Regeln wie der Login, `lib/auth-rules.ts`). Vorher kam ein korrekt signiertes
  Cookie für `angreifer@example.com` durch (lokal 200 statt 307); jetzt 307, und
  eine aus der Allowlist gestrichene Domain verliert den Zugang sofort statt
  nach Ablauf der Cookie-Laufzeit.
- **Produktion nimmt dasselbe Secret wie `.env.local`** (gemessen 2026-09-23 nach
  dem Deploy von `541014b`): ein lokal signiertes Cookie für
  `abnahme-claude@redaktion.example` bekommt auf der Live-Domain 200 und `/api/auth/me`
  nennt die Identität; für `angreifer@example.com` 307 und `user:null`; mit
  Zufalls-Secret 307. Wer `.env.local` hat, kommt also als jede
  Allowlist-Adresse auf die Live-Seite, niemand sonst. `.env.local` ist damit
  so schutzbedürftig wie ein Admin-Passwort. Rotieren: neuen Wert in Vercel
  (Production) und `.env.local` setzen, das meldet alle Nutzer ab.
- **Das Skript stellt nur Test-Identitäten aus** (`abnahme-…@`, Test
  `scripts/abnahme-cookie.test.ts`): ein Cookie für die Adresse des
  Betreibers oder einer Redakteurin wäre in Produktion ein Login als dieser Mensch, mit
  seinem Profil und seinen Abos. Die Sperre gilt für das Werkzeug, nicht für
  das Secret: wer es hat, kann selbst signieren. Ganz zu wäre es erst mit
  getrenntem Prod-Secret, dann geht Prod-Abnahme nur noch per Hand.

**Abnahme in Produktion** geht deshalb mit demselben Skript, nur mit der
Live-Domain in `open` und `--url`. Sie zählt in der Nutzungsstatistik mit
(Pseudonym der Test-Identität).
Zugangsschutz ohne Browser prüfen, nach jeder Änderung an `proxy.ts` oder der
Allowlist:

```
cd frontend; U=https://ratsmonitor.example.org
curl -s -o /dev/null -w '%{http_code}\n' $U/explorer                        # 307
curl -s -o /dev/null -w '%{http_code}\n' -b rm_user=$(node scripts/abnahme-cookie.mjs abnahme-x@example.com) $U/explorer   # 307
curl -s -o /dev/null -w '%{http_code}\n' -b rm_user=$(node scripts/abnahme-cookie.mjs) $U/explorer                        # 200
```

**Und zwar wörtlich `localhost`, nicht `127.0.0.1`.** Der Dev-Server hält
`localhost:<port>` für seinen Ursprung und weist Dev-Ressourcen von jeder anderen
Adresse ab (`⚠ Blocked cross-origin request to Next.js dev resource`, zu finden
in `.next/dev/logs/next-development.log`). Die Seite rendert dann vollständig,
**hydratisiert aber nicht**: jeder Klick verpufft folgenlos, auch der über CDP,
und die Konsole bleibt sauber. Das sieht aus wie ein kaputtes Bedienelement und
hat am 2026-08-27 eine Abnahme-Runde gekostet. Wer einen Klick ohne Wirkung
sieht, liest zuerst die Adresszeile.

## Allowlist

Welche Adressen sich anmelden dürfen, steht allein in der Env:
`AUTH_ALLOWED_DOMAINS` (komma-separierte Domains) und `AUTH_ALLOWED_EMAILS`
(einzelne Adressen), ausgewertet in `lib/auth-allowlist.ts`. Die feste Liste
`LOGIN_DOMAINS` im Code ist leer; wer eine Domain dauerhaft gegen eine fehlende
oder gekürzte Env absichern will, trägt sie dort ein (und in die Abschrift
`MUSS_REIN` in `lib/google-oauth.test.ts`). Domain-Match ist exakt (kein
Suffix), E-Mail-Match voll.

## Abgewiesener Login und Freischalten per Mail (seit 2026-10-15)

Wer sich mit einer Adresse außerhalb von Code und Env anmeldet, landet auf
`/anmelden?abgelehnt=1`; die Seite nennt die Domain (Cookie `rm_abgelehnt`,
10 min, nur die Domain, nie die Adresse) und sagt, dass der Betreiber informiert ist
und eine Mail kommt; ist `ZUGANG_KONTAKT_EMAIL` gesetzt, nennt sie diese Adresse
als Kontakt. Freemail-Domains (`gmail.com`, `web.de`, …) bekommen einen
eigenen Text ohne Domain-Versprechen.

- **Mail nur an den Betreiber** (`ERROR_REPORT_TO`, bewusst nicht `FEEDBACK_TO`), nach
  der Antwort per `after`. Je Adresse höchstens einmal in 30 Tagen, bewusst ohne
  Drossel je Domain (eine gedrosselte Adresse wartete sonst unsichtbar);
  scheitert der Versand, mailt der nächste Versuch.
  Logik: `lib/zugang-ablauf.ts`, `lib/zugang-anfrage.ts`.
- **Knöpfe „<domain> freischalten" und „Nur diese Adresse freischalten"** führen
  auf `/zugang/freischalten?t=…`. Das Token (`lib/zugang-token.ts`, Präfix
  `zugang:`, `USER_SESSION_SECRET`, 30 Tage) sagt nur, WAS; eine Adresse steht
  darin nur als HMAC. WER freischalten darf, entscheidet die Session:
  `ZUGANG_ADMIN_EMAILS` (die feste Liste `ZUGANG_ADMINS` in
  `lib/zugang-pruefung.ts` ist leer). Der Aufruf allein ändert nichts (Mail-Scanner);
  erst der Knopf (Server Action) schreibt die Freigabe und mailt alle Wartenden.
  Ein zweiter Klick holt gescheiterte Benachrichtigungen nach, mailt niemanden doppelt.
  Der Versand sperrt jede Adresse vorher für 10 Minuten (`benachrichtigung_laeuft`);
  bricht der Lauf ab, verfällt die Sperre, und ein späterer Klick holt die Mail nach.
- **Speicher** im privaten Bucket: `zugang/anfragen.json` und
  `zugang/freigaben.json`, beide per CAS (`lib/gcs-cas.ts`).
- **Der Proxy liest keinen Bucket.** Wer nur über `zugang/freigaben.json`
  hereinkommt, bekommt beim Login den mitsignierten Stempel `frei` ins
  Session-Cookie (`lib/user-session-core.ts`), und `verifyAllowedSession` lässt
  ihn durch. **Entziehen** heißt deshalb: Eintrag aus der Datei streichen UND
  `USER_SESSION_SECRET` drehen (meldet alle ab); sonst gilt der Stempel bis zum
  Ablauf des Cookies (30 Tage).
- Fällt der Bucket aus, wird gemeldet und abgewiesen; Code und Env tragen den
  Zugang der Redaktion weiter.
- Eine per Mail freigeschaltete Domain gehört auf Dauer trotzdem in
  `AUTH_ALLOWED_DOMAINS`, damit sie nicht am Bucket hängt.

## Zwei Schlösser vor `/feedback` und `/statistik`

`AUTH_PASSWORD` ist das **ZWEITE** von zwei Schlössern: seit dem Login-Zwang
liegt davor der Google-Login. Reihenfolge: Aufruf von `/feedback` ohne Konto →
`/anmelden` → nach dem Google-Login greift das Passwort-Gate → `/login`.

**Lokal fällt nur das Passwort-Gate weg** (seit 2026-09-23): `pnpm dev` lauscht
nur auf 127.0.0.1, und `proxy.ts` legt dann für Anfragen von localhost das
`rmfb_auth`-Cookie in den Request (`lib/dev-bypass.ts`, Test daneben). Der
Google-Login bleibt auch lokal Pflicht (Abnahme-Rezept oben);
`AUTH_DEV_BYPASS=off pnpm dev` zeigt wieder `/login`.

Werte und Ablageorte der Secrets: [env-vars.md](env-vars.md).
