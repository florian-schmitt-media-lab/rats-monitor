import { NextRequest, NextResponse } from 'next/server'
import { createHmac } from 'crypto'
import { SESSION_MAX_AGE_MS, USER_COOKIE, verifyAllowedSession } from '@/lib/user-session-core'
import { getAllowRules } from '@/lib/auth-rules'
import { kanalZiel } from '@/lib/analytics/kanal'
import { devBypassAllowed, headersWithSession } from '@/lib/dev-bypass'

// ZWEI SCHLÖSSER, hintereinander.
//
// 1. **Anmeldepflicht (rm_user, Google-Login).** Seit 2026-08 ist die ganze App
//    anmeldepflichtig. Das Werkzeug ist für eine Lokalpolitik-Redaktion
//    gebaut; Personendossiers und Nutzungsdaten gehören nicht offen ins Netz.
//    Geprüft wird ZENTRAL hier und nicht je Seite — eine Prüfung pro Seite
//    vergisst irgendwann eine Seite, der Matcher schützt neue Routen von selbst.
//    Der Matcher matcht deshalb ALLES und nimmt nur das Nötige aus (s. unten).
//
// 2. **Passwort-Gate (rmfb_auth).** Der Admin-Bereich (/feedback, /statistik,
//    /api/feedback-admin) bleibt zusätzlich enger als der Redaktionszugang.
//    Reihenfolge: Aufruf von /feedback ohne Google-Login → /anmelden → nach dem
//    Google-Login greift dieses zweite Schloss → /login.
//
// Was NICHT über diesen Proxy läuft und deshalb technisch öffentlich bleibt:
// der Such-Service, der Abo-Dienst, die public-read GCS-JSONs und die PDFs. Das
// sind öffentliche Ratsdokumente, bewusst offen gelassen; der Abo-Dienst wird
// separat gehärtet (er trägt personenbezogene Abos).

function getSessionToken(): string {
  const pw = process.env.AUTH_PASSWORD
  if (!pw) return ''
  return createHmac('sha256', pw).update('rmfb-session').digest('hex')
}

function hatPasswort(request: NextRequest): boolean {
  const authCookie = request.cookies.get('rmfb_auth')
  const expectedToken = getSessionToken()
  return Boolean(expectedToken && authCookie && authCookie.value === expectedToken)
}

function istAngemeldet(request: NextRequest): boolean {
  const secret = process.env.USER_SESSION_SECRET
  // Ohne konfiguriertes Secret gäbe es gar keine gültige Session — dann wäre die
  // ganze App unerreichbar. Also: kein Secret = kein Login-Zwang. Das ist die
  // Notbremse für eine Fehlkonfiguration, nicht der Normalfall.
  if (!secret) return true
  const token = request.cookies.get(USER_COOKIE)?.value
  if (!token) return false
  // Signatur, Alter UND Allowlist: ein gültig signiertes Cookie für eine
  // Adresse außerhalb der Allowlist kommt nicht durch (s. verifyAllowedSession).
  return verifyAllowedSession(token, secret, getAllowRules(), {
    maxAgeMs: SESSION_MAX_AGE_MS,
  }) !== null
}

// Pfade, die ohne Anmeldung erreichbar bleiben MÜSSEN.
const OFFEN = [
  '/anmelden', // die Anmeldeseite selbst
  '/api/auth/', // Start, Callback, Logout und /me (antwortet dann angemeldet:false)
  '/api/report-error', // Fehler der Anmeldeseite selbst müssen ankommen
  // Klick-Zähler aus den Alert-Mails. Muss VOR dem Gate liegen: die Route ist
  // nur ein Zwischenstopp und leitet auf den eigentlichen Deep-Link weiter —
  // erst DER läuft dann ganz normal in die Anmeldung samt `next=`-Rücksprung.
  // Hinter dem Gate verlöre der Klick genau das Ziel, das er transportiert.
  // Das Token ist HMAC-signiert und das Ziel zusätzlich pfad-gehärtet
  // (`lib/analytics/klick.ts`), die Route ist also kein Open Redirect.
  // ACHTUNG: `/api/nutzung/kennung` gehört NICHT hierher — sie gibt das
  // Pseudonym des Angemeldeten heraus und bleibt hinter dem Gate.
  '/api/klick',
  // Rückmeldung aus der Storyalarm-Mail („trifft zu“, „kein Fund“, „schon
  // bekannt“): die Mail antwortet ohne Login. Das Token ist HMAC-signiert und
  // setzt genau ein Urteil einer Person zu einem Fund; das Redirect-Ziel
  // entsteht nur aus der geprüften Fund-Id (`lib/storyalarm-token.ts`), der
  // Fund selbst liegt danach wieder hinter dem Gate.
  '/api/storyalarm/rueckmeldung',
]

function istOffen(pathname: string): boolean {
  return OFFEN.some((p) => (p.endsWith('/') ? pathname.startsWith(p) : pathname === p))
}

const NUR_MIT_PASSWORT = ['/feedback', '/statistik', '/api/feedback-admin']

function brauchtPasswort(pathname: string): boolean {
  return NUR_MIT_PASSWORT.some((p) => pathname === p || pathname.startsWith(`${p}/`))
}

/**
 * Eine Abweisung darf NIRGENDS zwischengespeichert werden.
 *
 * Sie hängt allein am Cookie des Aufrufers, trägt aber kein `Vary: Cookie` —
 * ein Browser-, CDN- oder Firmen-Proxy-Cache würde sie also für die URL selbst
 * merken und danach auch Angemeldeten die Umleitung auf /anmelden vorsetzen.
 *
 * Bis 2026-08-25 fiel das nicht auf, weil keine Regel den Antworten dieses
 * Proxys eine Frist gab. Dann bekam `/explorer` in `next.config.ts` ein
 * `Cache-Control: public, max-age=300` für seine RSC-Antworten — und
 * `headers()` kennt den Statuscode nicht, die Regel klebte also auch an der
 * 307 auf /anmelden. Statt die eine Regel zu verbiegen, sagt die Abweisung
 * jetzt selbst, was für sie gilt: Das schützt auch jede künftige Header-Regel.
 */
function nichtSpeichern<T extends Response>(res: T): T {
  res.headers.set('Cache-Control', 'no-store')
  return res
}

/**
 * Der Reverse-Proxy des PostHog-Browser-Skripts (`lib/analytics/kanal.ts`).
 *
 * Läuft VOR beiden Schlössern: das Skript sendet ohnehin nur für Angemeldete,
 * und eine Anmeldeprüfung hier schnitte Beacons ab, die beim Abmelden noch
 * unterwegs sind. Umgeschrieben wird HIER statt per `rewrites()` in
 * `next.config.ts`, weil nur hier die Anfrage-Header vor der Weitergabe
 * geändert werden können: **das Cookie fliegt raus.** Sonst reiste das
 * signierte Session-Token `rm_user` mit jeder Anfrage zu PostHog.
 *
 * Kein Schutz, sondern ein Relay: ohne Login erreicht man über `/kanal/*` jeden
 * Pfad auf eu.i.posthog.com, aber nur das, was der öffentliche `phc_`-Key dort
 * ohnehin darf. Der Zielhost ist fest (`lib/analytics/kanal.ts`).
 */
const KANAL_HEADER = ['content-type', 'content-encoding', 'content-length', 'user-agent', 'accept', 'accept-encoding']

function kanal(request: NextRequest, ziel: string) {
  // Allowlist statt nur das Cookie zu streichen: auf Vercel hängen IP, Stadt
  // und Koordinaten als x-forwarded-*/x-vercel-ip-* an jeder Anfrage.
  const headers = new Headers()
  for (const name of KANAL_HEADER) {
    const wert = request.headers.get(name)
    if (wert !== null) headers.set(name, wert)
  }
  headers.set('host', new URL(ziel).host)
  return NextResponse.rewrite(new URL(ziel), { request: { headers } })
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl

  const ziel = kanalZiel(pathname, search)
  if (ziel) return kanal(request, ziel)

  // Schrägstrich am Ende: der Redirect, den Next selbst macht, solange
  // `skipTrailingSlashRedirect` (next.config.ts) aus ist. Er ist aus, weil
  // posthog-js an `/kanal/e/` sendet und Next jedes Ereignis sonst erst per 308
  // auf `/kanal/e` umleitete. Für alle anderen Pfade bleibt es beim alten.
  if (pathname !== '/' && pathname.endsWith('/')) {
    // Plain URL statt nextUrl.clone(): NextURL hängt den Schrägstrich je nach
    // Konfiguration beim Serialisieren wieder an.
    const ohne = new URL(request.url)
    ohne.pathname = pathname.replace(/\/+$/, '') || '/'
    return NextResponse.redirect(ohne, 308)
  }

  // --- Schloss 1: Anmeldepflicht ---
  if (!istOffen(pathname) && !istAngemeldet(request)) {
    if (pathname.startsWith('/api/')) {
      // API-Aufrufe bekommen 401 (kein Redirect — Clients erwarten JSON).
      return nichtSpeichern(Response.json({ error: 'Unauthorized' }, { status: 401 }))
    }
    const ziel = new URL('/anmelden', request.url)
    // MIT Query: In Feedback-Mails und Lesezeichen stehen gefilterte
    // Explorer-Links und PDF-Links (src + q). Ohne die Query wäre der
    // Rücksprung wertlos.
    ziel.searchParams.set('next', `${pathname}${search}`)
    return nichtSpeichern(NextResponse.redirect(ziel))
  }

  // --- Schloss 2: Passwort-Gate des Admin-Bereichs ---
  // Lokaler Dev-Bypass (lib/dev-bypass.ts) NUR für dieses Schloss: auf
  // `pnpm dev` (nur 127.0.0.1) gilt localhost als im Admin-Bereich angemeldet.
  // Der Google-Login oben bleibt Pflicht. In jedem Build ist das toter Code.
  const token = getSessionToken()
  const pwCookie = hatPasswort(request)
  const bypass = !pwCookie && token !== '' && devBypassAllowed(request.headers)
  const authed = pwCookie || bypass
  const pass = () => {
    if (bypass) {
      return NextResponse.next({ request: { headers: headersWithSession(request.headers, 'rmfb_auth', token) } })
    }
    return NextResponse.next()
  }

  if (brauchtPasswort(pathname) && !authed) {
    if (pathname.startsWith('/api/')) {
      return nichtSpeichern(Response.json({ error: 'Unauthorized' }, { status: 401 }))
    }
    const loginUrl = new URL('/login', request.url)
    loginUrl.searchParams.set('next', pathname)
    return nichtSpeichern(NextResponse.redirect(loginUrl))
  }

  return pass()
}

export const config = {
  matcher: [
    // Alles — AUSSER dem, was der Browser braucht, bevor es eine Session gibt:
    // Nexts eigene Assets, das Favicon und die statischen Dateien aus public/
    // (darunter das Hintergrundbild der Anmeldeseite). Wäre eines davon
    // blockiert, zeigte /anmelden eine weiße Seite.
    //
    // Der letzte Alternativ-Zweig nimmt die statischen Dateien aus public/ aus.
    // Er zählt die erlaubten Endungen AUF, statt „irgendeine Endung" zu sagen:
    // die Annahme „Routen der App haben keine Endung" war falsch. Die
    // Detailseiten tragen die Quell-Kennung im Pfad, und die enthält oft einen
    // Punkt (bei manchen RIS jede Vorlage, z.B. `musterstadt:DS.2026.041`).
    // `.../vorlage/musterstadt/DS.2026.041` sah für den alten Ausdruck aus wie eine Datei und lief
    // damit am Login-Zwang vorbei — ausgerechnet bei URLs, die so in den
    // Abo-Benachrichtigungen stehen. Neue Dateitypen in public/ hier ergänzen.
    // Der PostHog-Kanal braucht den Proxy AUCH für Dateien (`.js` ist oben
    // ausgenommen), sonst ginge das Cookie dort ungefiltert mit.
    '/kanal/:path*',
    '/((?!_next/static|_next/image|favicon\\.ico|.*\\.(?:ico|png|jpg|jpeg|gif|svg|webp|avif|css|js|mjs|map|wasm|json|txt|xml|woff|woff2|ttf|otf|mp4|webm|pdf)$).*)',
  ],
}
