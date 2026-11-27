// In-Memory-Rate-Limiter für die Zusammenfassungs-Regenerierung: pro Nutzer
// (Session-E-Mail) höchstens MAX_PER_WINDOW OpenAI-Aufrufe pro Stunde. Eigenes
// Modul statt Umbau von lib/rate-limit.ts (das zählt FEHLversuche pro IP fürs
// Login-Gate — andere Semantik). State lebt pro Serverless-Instanz und wird
// beim Cold Start vergessen — hier okay: die Grenze soll versehentliches
// Kosten-Runaway eingeloggter Redakteure abfangen, keinen Angreifer (der
// bräuchte erst eine Allowlist-Google-Session).

const WINDOW_MS = 60 * 60 * 1000;
export const MAX_PER_WINDOW = 20;

type Entry = { count: number; resetAt: number };

const counts = new Map<string, Entry>();

/** Verbraucht einen Aufruf; blockt mit retryAfterSec, wenn das Kontingent weg ist. */
export function consumeRegenerateLimit(
  email: string,
  now: number = Date.now(),
): { allowed: true } | { allowed: false; retryAfterSec: number } {
  const entry = counts.get(email);
  if (!entry || entry.resetAt < now) {
    counts.set(email, { count: 1, resetAt: now + WINDOW_MS });
    return { allowed: true };
  }
  if (entry.count >= MAX_PER_WINDOW) {
    return { allowed: false, retryAfterSec: Math.ceil((entry.resetAt - now) / 1000) };
  }
  entry.count++;
  return { allowed: true };
}

/** Nur für Tests: Zähler zurücksetzen. */
export function resetRegenerateLimit(): void {
  counts.clear();
}
