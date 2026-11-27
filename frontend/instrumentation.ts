// Kopieren nach: instrumentation.ts (am Projekt-Root, NICHT in app/ oder lib/)
//
// Next.js Instrumentation Hook. `onRequestError` feuert für JEDEN unbehandelten
// Fehler in:
//   - Server Components / Pages
//   - Route Handlers (app/api/**)
//   - Server Actions
//   - Middleware
//
// Das ist die letzte Verteidigungslinie: alles, was aus dem try/catch einer
// Route rauskommt (oder gar nicht erst in einem ist), landet hier und wird
// per Mail gemeldet.
//
// Voraussetzung: `instrumentationHook: true` in next.config.js (bei Next < 15)
// oder einfach in der Root liegen lassen (Next 15+ enabled by default).

export async function register() {
  // No setup needed — Resend client is lazy-initialised inside the reporter.
}

export async function onRequestError(
  err: unknown,
  request: {
    path?: string;
    method?: string;
    headers?: { [key: string]: string };
  },
  errorContext: {
    routerKind?: string;
    routePath?: string;
    routeType?: string;
    revalidateReason?: string;
    renderSource?: string;
  }
): Promise<void> {
  try {
    // Lazy import to keep the Edge-Runtime cold-start path slim.
    const { reportServerError } = await import(
      './lib/error-reporting/server-reporter'
    );
    await reportServerError(err, {
      source: 'server-instrumentation',
      url: request?.path ?? null,
      custom_context: {
        method: request?.method,
        routerKind: errorContext?.routerKind,
        routePath: errorContext?.routePath,
        routeType: errorContext?.routeType,
        renderSource: errorContext?.renderSource,
        revalidateReason: errorContext?.revalidateReason,
        userAgent: request?.headers?.['user-agent'],
      },
    });
  } catch (innerErr) {
    console.error('[instrumentation] onRequestError reporter failed', innerErr);
  }
}
