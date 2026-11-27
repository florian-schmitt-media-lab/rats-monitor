// In-Memory-Limit je Nutzer (Session-E-Mail): höchstens `max` Aufrufe pro
// Fenster. Dieselbe Form wie lib/regenerate-rate-limit.ts, aber als Fabrik,
// damit jede Route ihren eigenen Zähler hat. State lebt pro Serverless-
// Instanz und ist nach einem Cold Start vergessen; das reicht, denn gebremst
// werden eingeloggte Redakteure (versehentlich), keine anonymen Angreifer.

type Entry = { count: number; resetAt: number };

export type LimitErgebnis = { allowed: true } | { allowed: false; retryAfterSec: number };

export function createNutzerLimit(opts: { windowMs: number; max: number }) {
  const counts = new Map<string, Entry>();
  return {
    consume(email: string, now: number = Date.now()): LimitErgebnis {
      const entry = counts.get(email);
      if (!entry || entry.resetAt < now) {
        counts.set(email, { count: 1, resetAt: now + opts.windowMs });
        return { allowed: true };
      }
      if (entry.count >= opts.max) {
        return { allowed: false, retryAfterSec: Math.ceil((entry.resetAt - now) / 1000) };
      }
      entry.count++;
      return { allowed: true };
    },
  };
}
