# Error Reporting

> Lesen vor Arbeit an neuen API-Routen/Flows.

Das Fehler-Reporting liegt in `lib/error-reporting/`.
Jeder Fehler löst automatisch eine ausführliche Debug-Mail an `absender@example.org`
aus (Resend, Absender `errors@example.org`). Env-Vars: `RESEND_API_KEY`,
`ERROR_REPORT_FROM`, `ERROR_REPORT_TO`, `NEXT_PUBLIC_APP_NAME` (lokal in `.env.local`,
auf Vercel für production+preview+development gesetzt; im Code als Fallback hardcodiert).

**Aktive Säulen (diese App ist eine öffentliche, read-only Demo):**

1. **`instrumentation.ts`** fängt alle unhandled Server-Errors (Server-Components wie
   `app/page.tsx` beim GCS-Fetch, Route-Handler, Server-Actions). Nichts zu tun.
2. **`app/error.tsx` + `app/global-error.tsx`** fangen alle unhandled Frontend-Errors
   (Render von `explorer-client.tsx`, Effects). Der User sieht eine freundliche
   Meldung („Der Entwickler wurde automatisch informiert"), parallel geht die Mail raus.
3. **`apiServerError(err, request, ctx)`** wrappt API-Route catch-Blöcke + inline-500s →
   gibt 500 zurück UND mailt. Bereits in `app/api/revalidate/route.ts` eingebaut.
4. **`toastReportError`** (Admin-Frontend-Catches nach `fetch` mit Toast) ist hier
   **bewusst nicht eingebaut** — es gibt kein Toast-System (`sonner` ist nicht
   installiert). Die vorhandenen Client-`fetch`-Mutations-Flows (Feedback-Modal
   `/api/feedback`, Zusammenfassungs-Regenerierung `/api/regenerate-summary`)
   zeigen Fehler stattdessen inline an und melden per `reportError(err, ctx)` —
   das ist das etablierte Muster dieser App. Falls später ein Toast-System
   dazukommt, `toastReportError` nachrüsten.

**Bei neuen Features immer mitdenken:**

- Wichtige User-Aktionen vorab markieren: `addBreadcrumb('action', 'beschreibung', { relevanteDaten })`
  (z.B. vor PDF-Öffnen, Filter-Aktionen, Gremium-Popover) — landet in der nächsten Mail.
- **Neue API-Routen**: catch-Block UND jeden inline-500 mit
  `apiServerError(err, request, { route, custom_context })` wrappen — sonst sieht
  `instrumentation.ts` den Fehler nicht (kein Throw = kein Hook).
- **Neue Client-`fetch`-Flows mit sichtbarem User-Feedback** (käme nur mit Admin-UI):
  `toastReportError(err, { action, userMessage, custom_context })` statt nacktem `toast.error`.
- **Silent fallback** (catch zeigt absichtlich kein UI-Feedback): `reportError(err, ctx)` direkt.
- Niemals `.catch(() => {})` und niemals `} catch { /* ignore */ }` — entweder reporten oder bubbeln lassen.

Skill erneut triggern (z.B. „check ob das Error-Reporting dieses neue Feature abdeckt"),
wenn ein größerer neuer Flow dazukommt.
