// analytics: Fehlerseite, reportError meldet den Fehler, Neuladen hat keinen Recherchewert
// Kopieren nach: app/global-error.tsx
//
// Fängt Fehler ab, die bereits im Root-Layout passieren — also bevor
// der normale error.tsx greifen kann. Rendert daher ein eigenes
// <html>/<body>, weil das Layout möglicherweise selbst kaputt ist.
//
// Nur in Production aktiv; im Dev-Modus zeigt Next.js weiterhin
// seinen eigenen Error-Overlay.

'use client';

import { useEffect } from 'react';
import { reportError } from '@/lib/error-reporting/reporter';
// Eigenes <html>/<body> → globals.css importieren, damit Farb-Variablen und
// der prefers-color-scheme-Dark-Mode auch auf dieser Notfallseite greifen.
import './globals.css';

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    reportError(error, {
      source: 'global-error-boundary',
      digest: error.digest,
    });
  }, [error]);

  return (
    <html lang="de">
      <body style={{ margin: 0, fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif' }}>
        <div style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          minHeight: '100vh',
          padding: '2rem',
          textAlign: 'center',
        }}>
          <div style={{ maxWidth: 480 }}>
            <h1 style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>
              Etwas ist schiefgelaufen.
            </h1>
            <p style={{ color: 'var(--muted, #555)', marginBottom: '0.5rem' }}>
              Der Entwickler wurde automatisch informiert und schaut sich das an.
            </p>
            {error.digest && (
              <p style={{ color: 'var(--muted, #999)', fontSize: '0.85rem', marginBottom: '1.5rem', fontFamily: 'ui-monospace, monospace' }}>
                Referenz: {error.digest}
              </p>
            )}
            <button
              onClick={() => reset()}
              style={{
                padding: '0.5rem 1.25rem',
                background: 'var(--ink, #111)',
                color: 'var(--panel, white)',
                border: 'none',
                borderRadius: '0.375rem',
                cursor: 'pointer',
                fontSize: '0.95rem',
                marginTop: '1rem',
              }}
            >
              Nochmal versuchen
            </button>
          </div>
        </div>
      </body>
    </html>
  );
}
