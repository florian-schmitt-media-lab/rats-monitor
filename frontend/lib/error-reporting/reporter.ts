// Kopieren nach: lib/error-reporting/reporter.ts
//
// Client-seitige Funktion, die Fehler an /api/report-error schickt.
// Sammelt automatisch Browser-/User-Kontext, hängt Breadcrumbs und
// Custom-Context an.
//
// Sicheres Fallback-Verhalten: Wenn der Report-Request selbst scheitert,
// wird das NICHT an den User durchgereicht — die UI hat eh schon einen
// Fehler, ein Reporting-Fehler obendrauf hilft niemandem.

import { getBreadcrumbs } from './breadcrumbs';
import { getClientDebugContext } from '@/lib/client-context';
import type { ErrorReportPayload } from './email-template';

/**
 * Meldet einen Fehler an den Server. Ruft automatisch alle verfügbaren
 * Browser-/User-Metadaten ab und hängt Breadcrumbs + Custom-Context an.
 *
 * @param error Der Fehler (Error-Instanz oder beliebiges Error-artiges Objekt)
 * @param context Freies Objekt mit projektspezifischen Daten.
 *                Beispiele:
 *                - { action: 'generate-pdf', templateId, pageCount }
 *                - { action: 'send-message', recipient, bodyLength }
 *                - { action: 'upload-file', fileName, fileSize }
 *                Hier alles reinwerfen, was beim Debugging helfen würde —
 *                Formular-State, zuletzt-gesehene-Daten, UI-State, etc.
 */
export async function reportError(
  error: unknown,
  context?: Record<string, unknown>,
): Promise<void> {
  if (typeof window === 'undefined') return; // Server-seitig nichts tun

  try {
    const payload: ErrorReportPayload = {
      error: normalizeError(error),
      url: window.location.href,
      timestamp: new Date().toISOString(),
      referrer: document.referrer || undefined,
      breadcrumbs: getBreadcrumbs(),
      context,
      // Browser-/Umgebungs-Kontext (userAgent, viewport, screen, locale,
      // timezone, connection, environment, build) aus dem gemeinsamen Helfer.
      ...getClientDebugContext(),
    };

    await fetch('/api/report-error', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      keepalive: true, // Damit der Request auch durchgeht, wenn der User die Seite schließt
    });
  } catch {
    // Reporting darf nie selbst einen sichtbaren Fehler produzieren
  }
}

function normalizeError(error: unknown): ErrorReportPayload['error'] {
  if (error instanceof Error) {
    return {
      name: error.name,
      message: error.message,
      stack: error.stack,
      digest: (error as Error & { digest?: string }).digest,
    };
  }
  if (typeof error === 'object' && error !== null && 'message' in error) {
    const e = error as { name?: string; message: string; stack?: string; digest?: string };
    return {
      name: e.name || 'Error',
      message: String(e.message),
      stack: e.stack,
      digest: e.digest,
    };
  }
  return {
    name: 'Error',
    message: String(error),
  };
}
