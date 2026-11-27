// Passwort-Gate für die /feedback-Admin-Seite (password-screen-Skill).
// Timing-sichere Passwort-Prüfung + HMAC-signiertes Session-Cookie.
// Der öffentliche Explorer (/) bleibt ungeschützt — nur /feedback und die
// /api/feedback-admin-Routen liegen hinter diesem Gate (siehe proxy.ts).

import { cookies } from 'next/headers'
import { createHash, createHmac, timingSafeEqual } from 'crypto'

const AUTH_COOKIE = 'rmfb_auth'

const DAY_IN_SECONDS = 60 * 60 * 24
const DEFAULT_SESSION_DAYS = 7
const REMEMBER_ME_YEARS = 10

function getPassword(): string {
  const pw = process.env.AUTH_PASSWORD
  if (!pw) throw new Error('AUTH_PASSWORD environment variable is not set')
  return pw
}

function getSessionToken(): string {
  return createHmac('sha256', getPassword())
    .update('rmfb-session')
    .digest('hex')
}

export async function verifyPassword(password: string): Promise<boolean> {
  const expected = createHash('sha256').update(getPassword()).digest()
  const actual = createHash('sha256').update(password).digest()
  return timingSafeEqual(expected, actual)
}

export async function setAuthCookie(remember: boolean) {
  const cookieStore = await cookies()
  cookieStore.set(AUTH_COOKIE, getSessionToken(), {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
    path: '/',
    maxAge: remember
      ? DAY_IN_SECONDS * 365 * REMEMBER_ME_YEARS
      : DAY_IN_SECONDS * DEFAULT_SESSION_DAYS,
  })
}

export async function clearAuthCookie() {
  const cookieStore = await cookies()
  cookieStore.delete(AUTH_COOKIE)
}

export function getExpectedCookieValue(): string {
  return getSessionToken()
}
