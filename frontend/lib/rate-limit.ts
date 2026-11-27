// In-Memory-Rate-Limiter für den Login (password-screen-Skill).
// Fallback ohne DB: State lebt pro Serverless-Instanz und wird beim Cold Start
// vergessen, auf Vercel also leicht umgehbar — reicht aber, um naive
// Brute-Force gegen das /feedback-Gate auszubremsen (10 Versuche / 15 Min / IP).

const WINDOW_MS = 15 * 60 * 1000
const MAX_ATTEMPTS = 10

type Entry = { count: number; resetAt: number }

const attempts = new Map<string, Entry>()

export function checkRateLimit(ip: string): {
  allowed: boolean
  retryAfterSec?: number
} {
  const now = Date.now()
  const entry = attempts.get(ip)

  if (!entry || entry.resetAt < now) return { allowed: true }

  if (entry.count >= MAX_ATTEMPTS) {
    return {
      allowed: false,
      retryAfterSec: Math.ceil((entry.resetAt - now) / 1000),
    }
  }

  return { allowed: true }
}

export function recordFailedAttempt(ip: string): void {
  const now = Date.now()
  const entry = attempts.get(ip)
  if (!entry || entry.resetAt < now) {
    attempts.set(ip, { count: 1, resetAt: now + WINDOW_MS })
  } else {
    entry.count++
  }
}

export function clearAttempts(ip: string): void {
  attempts.delete(ip)
}
