import { NextRequest } from 'next/server'
import { verifyPassword, setAuthCookie } from '@/lib/auth'
import {
  checkRateLimit,
  recordFailedAttempt,
  clearAttempts,
} from '@/lib/rate-limit'
import { apiServerError } from '@/lib/error-reporting/api-route'

// Rate-Limit-Key. Der LINKESTE X-Forwarded-For-Token ist client-kontrolliert
// (frei spoofbar) und darf NICHT als Identität dienen, sonst umgeht ein
// Angreifer den Limiter mit einer zufälligen IP pro Request. Auf Vercel ist
// x-real-ip die plattformgesetzte echte Client-IP (überschreibt Client-Werte);
// Fallback ist der RECHTESTE XFF-Hop = der von Vercel angehängte.
function getClientIp(request: NextRequest): string {
  const realIp = request.headers.get('x-real-ip')?.trim()
  if (realIp) return realIp
  const parts =
    request.headers
      .get('x-forwarded-for')
      ?.split(',')
      .map((s) => s.trim())
      .filter(Boolean) ?? []
  return parts[parts.length - 1] ?? 'unknown'
}

export async function POST(request: NextRequest) {
  try {
    const ip = getClientIp(request)

    const rate = await checkRateLimit(ip)
    if (!rate.allowed) {
      const sec = rate.retryAfterSec ?? 0
      const wait =
        sec >= 60
          ? `${Math.ceil(sec / 60)} Minute${Math.ceil(sec / 60) === 1 ? '' : 'n'}`
          : `${sec} Sekunde${sec === 1 ? '' : 'n'}`
      return Response.json(
        { error: `Zu viele Fehlversuche. Bitte in ${wait} erneut versuchen.` },
        { status: 429, headers: { 'Retry-After': String(sec) } },
      )
    }

    const { password, remember } = await request.json()

    if (!password) {
      return Response.json({ error: 'Passwort erforderlich' }, { status: 400 })
    }

    const valid = await verifyPassword(password)
    if (!valid) {
      await recordFailedAttempt(ip)
      return Response.json({ error: 'Falsches Passwort' }, { status: 401 })
    }

    await clearAttempts(ip)
    await setAuthCookie(!!remember)

    return Response.json({ success: true })
  } catch (error) {
    return apiServerError(error, request, { route: 'auth-login' })
  }
}
