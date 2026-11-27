// Kopieren nach: lib/error-reporting/server-reporter.ts
//
// Server-seitiges Pendant zu reporter.ts. Wird in instrumentation.ts und in
// den apiServerError-Helpern benutzt, um Fehler direkt per Resend zu mailen
// — ohne Umweg über den /api/report-error HTTP-Endpoint (wir sind ja schon
// server-side).
//
// Sicheres Fallback-Verhalten: schluckt eigene Fehler, schreibt nur console.error,
// bricht niemals den Caller (egal ob API-Route, Cron oder Webhook).

import { Resend } from 'resend';
import {
  renderErrorEmail,
  type ErrorReportPayload,
} from '@/lib/error-reporting/email-template';

const FROM_EMAIL = process.env.ERROR_REPORT_FROM || 'errors@example.org';
const TO_EMAIL = process.env.ERROR_REPORT_TO || 'absender@example.org';
const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || 'Ratsmonitor Explorer';

export interface ServerReportContext {
  /** Wo der Fehler herkommt — hilft beim Sortieren der Mails */
  source?:
    | 'server-instrumentation'
    | 'server-api'
    | 'server-cron'
    | 'server-qstash'
    | 'server-webhook'
    | 'server-manual';
  /** Request-URL falls verfügbar */
  url?: string | null;
  /** Projektspezifischer Kontext */
  custom_context?: Record<string, unknown>;
  /** Optional: User-Identität */
  user_id?: string | null;
  user_email?: string | null;
}

let _resend: Resend | null = null;
function getResend(): Resend | null {
  if (_resend) return _resend;
  const key = process.env.RESEND_API_KEY;
  if (!key) return null;
  _resend = new Resend(key);
  return _resend;
}

/**
 * Server-side error reporter. Sends a Resend mail. Never throws.
 *
 * Use this in:
 *  - instrumentation.ts onRequestError (catches unhandled server errors)
 *  - Cron / QStash / Webhook catch-blocks
 *  - The apiServerError helper (which wraps API-route catch-blocks)
 */
export async function reportServerError(
  err: unknown,
  ctx: ServerReportContext = {}
): Promise<void> {
  try {
    const error = toError(err);

    const payload: ErrorReportPayload = {
      error: {
        name: error.name,
        message: error.message,
        stack: error.stack,
        // Next.js setzt `error.digest` bei Server-Errors automatisch
        digest: (err as { digest?: string })?.digest,
      },
      url: ctx.url ?? undefined,
      timestamp: new Date().toISOString(),
      environment:
        (process.env.VERCEL_ENV as 'development' | 'preview' | 'production') ??
        process.env.NODE_ENV ??
        'development',
      user:
        ctx.user_id || ctx.user_email
          ? {
              id: ctx.user_id ?? undefined,
              email: ctx.user_email ?? undefined,
            }
          : undefined,
      context: {
        source: ctx.source ?? 'server-manual',
        ...(ctx.custom_context ?? {}),
      },
      build: {
        commitSha:
          process.env.VERCEL_GIT_COMMIT_SHA ??
          process.env.NEXT_PUBLIC_COMMIT_SHA ??
          undefined,
        deployUrl: process.env.VERCEL_URL
          ? `https://${process.env.VERCEL_URL}`
          : undefined,
      },
    };

    const resend = getResend();
    if (!resend) {
      console.error(
        '[error-reporting] RESEND_API_KEY missing — skipping mail',
        { source: ctx.source, message: error.message }
      );
      return;
    }

    const { subject, html, text } = renderErrorEmail(payload, {
      appName: APP_NAME,
    });

    const { error: sendError } = await resend.emails.send({
      from: FROM_EMAIL,
      to: TO_EMAIL,
      subject,
      html,
      text,
    });

    if (sendError) {
      console.error('[error-reporting] Resend failed:', sendError);
    }
  } catch (innerErr) {
    // Last-resort: never let the reporter break the caller.
    console.error('[error-reporting] reportServerError crashed:', innerErr);
  }
}

function toError(err: unknown): Error {
  if (err instanceof Error) return err;
  if (typeof err === 'string') return new Error(err);
  try {
    return new Error(JSON.stringify(err));
  } catch {
    return new Error(String(err));
  }
}
