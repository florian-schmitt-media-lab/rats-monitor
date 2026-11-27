// Kopieren nach: lib/error-reporting/BreadcrumbsProvider.tsx
//
// Client Component, die Breadcrumb-Listener installiert.
// Als äußerste Client-Komponente im Root-Layout rendern.
//
// Fängt außerdem unhandled Promise-Rejections und window.onerror —
// beides Fälle, die sonst durch die React Error Boundaries rutschen.

'use client';

import { useEffect } from 'react';
import { installBreadcrumbListeners } from './breadcrumbs';
import { reportError } from './reporter';

export function BreadcrumbsProvider({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    const cleanup = installBreadcrumbListeners();

    const onUnhandledRejection = (event: PromiseRejectionEvent) => {
      reportError(event.reason, { source: 'unhandledrejection' });
    };
    const onWindowError = (event: ErrorEvent) => {
      reportError(event.error || new Error(event.message), {
        source: 'window.onerror',
        filename: event.filename,
        lineno: event.lineno,
        colno: event.colno,
      });
    };

    window.addEventListener('unhandledrejection', onUnhandledRejection);
    window.addEventListener('error', onWindowError);

    return () => {
      cleanup();
      window.removeEventListener('unhandledrejection', onUnhandledRejection);
      window.removeEventListener('error', onWindowError);
    };
  }, []);

  return <>{children}</>;
}
