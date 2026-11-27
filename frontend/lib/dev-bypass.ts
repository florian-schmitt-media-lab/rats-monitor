// Dev-Bypass für das Passwort-Gate: auf einem loopback-gebundenen `next dev`
// gilt jede Anfrage von localhost als angemeldet. Reine Entscheidung ohne
// Next-Imports, damit proxy.ts sie lädt und Vitest sie ohne Mocks prüft.
//
// Fünf Schlösser, alle müssen offen sein:
// 1. NODE_ENV === 'development'. Next setzt den Wert beim Bundeln fest
//    (build/define-env.js); in `next build` ist dieser Zweig toter Code,
//    auch auf Vercel Preview. Wörtlich `process.env.NODE_ENV` schreiben,
//    sonst greift das Inlining nicht.
// 2. Der Server lauscht nur auf loopback. Next schreibt seine gebundene
//    Adresse nach __NEXT_PRIVATE_ORIGIN (server/lib/start-server.js); ohne
//    `--hostname 127.0.0.1` steht dort http://localhost:<port>, dann bleibt
//    der Bypass aus. Diese Schranke kann kein Client fälschen. Ändert Next
//    den Namen, fällt der Bypass aus, nicht auf (fail-closed), die Warnung
//    unten nennt den Grund.
// 3. AUTH_DEV_BYPASS ist nicht 'off' (zum Testen der Login-Seite).
// 4. Host und x-forwarded-for sind loopback. Beide setzt der Client
//    (base-server.js füllt x-forwarded-for nur per ??= vom Socket), das ist
//    also ein Stolperdraht gegen Fehlbedienung, keine Sicherheitsgrenze.
// 5. Die Anfrage kommt nicht von einer fremden Seite. Ohne dieses Schloss
//    könnte jede Website, die der Betreiber im Browser öffnet, per Formular-POST
//    an http://localhost:<port>/api/... als angemeldet handeln (CSRF): die
//    Anfrage kommt ja wirklich von 127.0.0.1 mit Host localhost, und das
//    SameSite-Cookie, das sonst schützt, braucht der Bypass nicht. Browser
//    schicken Sec-Fetch-Site (same-origin | same-site | cross-site | none)
//    und bei POST ein Origin; beides kann eine Webseite nicht fälschen.
//    Durch kommen nur same-origin, none (eingetippte URL, Lesezeichen) und
//    Anfragen ohne diese Header (curl, Skripte auf dem eigenen Mac).

const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

function hostIsLoopback(host: string | null): boolean {
  if (!host) return false
  const name = host.replace(/:\d+$/, '').toLowerCase()
  return LOOPBACK_HOSTS.has(name) || name.endsWith('.localhost')
}

function originHost(origin: string): string | null {
  try {
    return new URL(origin).host
  } catch {
    return null
  }
}

function ipIsLoopback(ip: string): boolean {
  const v = ip.trim().replace(/^::ffff:/i, '')
  return v === '::1' || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(v)
}

export type DevBypassVerdict = { allowed: true } | { allowed: false; reason: string }

export function devBypassVerdict(
  headers: Headers,
  env: Record<string, string | undefined> = process.env,
): DevBypassVerdict {
  if (process.env.NODE_ENV !== 'development') return { allowed: false, reason: 'NODE_ENV ist nicht development' }
  if (env.VERCEL) return { allowed: false, reason: 'läuft auf Vercel' }
  if (env.AUTH_DEV_BYPASS === 'off') return { allowed: false, reason: 'AUTH_DEV_BYPASS=off' }
  const origin = env.__NEXT_PRIVATE_ORIGIN ?? ''
  if (!/^https?:\/\/(127\.0\.0\.1|\[::1\]):\d+$/.test(origin)) {
    return {
      allowed: false,
      reason: `Dev-Server lauscht nicht nur auf loopback (${origin || 'Adresse unbekannt'}); scripts.dev braucht --hostname 127.0.0.1`,
    }
  }
  const host = headers.get('host')
  if (!hostIsLoopback(host)) return { allowed: false, reason: `Host ${host ?? '(fehlt)'} ist nicht localhost` }
  const xff = headers.get('x-forwarded-for')
  if (!xff || !xff.split(',').every(ipIsLoopback)) {
    return { allowed: false, reason: `x-forwarded-for ${xff ?? '(fehlt)'} ist nicht loopback` }
  }
  const site = headers.get('sec-fetch-site')
  if (site && site !== 'same-origin' && site !== 'none') {
    return { allowed: false, reason: `Anfrage von fremder Seite (Sec-Fetch-Site ${site})` }
  }
  const origin2 = headers.get('origin')
  if (origin2 && origin2 !== 'null' && !hostIsLoopback(originHost(origin2))) {
    return { allowed: false, reason: `Anfrage von fremder Seite (Origin ${origin2})` }
  }
  if (origin2 === 'null') return { allowed: false, reason: 'Anfrage mit Origin null (Sandbox/Datei)' }
  return { allowed: true }
}

const warned = new Set<string>()

/** Für den Proxy: Entscheidung plus einmalige Meldung je Grund in der Dev-Konsole. */
export function devBypassAllowed(headers: Headers): boolean {
  const verdict = devBypassVerdict(headers)
  const key = verdict.allowed ? 'an' : verdict.reason
  if (process.env.NODE_ENV === 'development' && !warned.has(key)) {
    warned.add(key)
    console.warn(
      verdict.allowed
        ? '[auth] Dev-Bypass aktiv: Anfragen von localhost gelten als angemeldet (AUTH_DEV_BYPASS=off schaltet ab).'
        : `[auth] Dev-Bypass aus: ${verdict.reason}`,
    )
  }
  return verdict.allowed
}

/**
 * Legt das Session-Cookie in die weitergereichten Request-Header, damit auch
 * Server Components, Route Handler und Server Actions die Sitzung sehen.
 * Bewusst kein Set-Cookie: AUTH_DEV_BYPASS=off zeigt sofort die Login-Seite.
 */
export function headersWithSession(headers: Headers, cookieName: string, token: string): Headers {
  const next = new Headers(headers)
  const kept = (next.get('cookie') ?? '')
    .split(/;\s*/)
    .filter((pair) => pair && !pair.startsWith(`${cookieName}=`))
  next.set('cookie', [...kept, `${cookieName}=${token}`].join('; '))
  return next
}
