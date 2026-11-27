/** Sendet diese Umgebung überhaupt Nutzungsdaten?
 *
 *  Preview-Deploys und `next dev` dürfen die Zahlen der Redaktion nicht
 *  verfälschen: die eigene Entwicklungsarbeit des Betreibers ist keine Nutzung. Die
 *  Variable wird zur Build-Zeit inlined. `NEXT_PUBLIC_NUTZUNG_DEV=1` ist der
 *  Notausgang, um Tracker und PostHog-Skript lokal zu entwickeln. Gilt für
 *  beide Wege (`tracker.ts`, `PosthogTracker.tsx`). */
export function sendenErlaubt(): boolean {
  if (process.env.NEXT_PUBLIC_NUTZUNG_DEV === "1") return true;
  return process.env.NEXT_PUBLIC_VERCEL_ENV === "production";
}
