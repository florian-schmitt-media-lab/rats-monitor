// analytics: Fehlerseite, reportError meldet den Fehler, Neuladen hat keinen Recherchewert
// Kopieren nach: app/error.tsx  (oder app/[locale]/error.tsx bei i18n)
//
// Route-Segment-Error-Boundary: fängt Fehler aus Server Components,
// Client Components und Route Handlers innerhalb dieses Segments ab.

'use client';

import { useEffect } from 'react';
import { reportError } from '@/lib/error-reporting/reporter';

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Automatisch melden, sobald die Boundary gerendert wird.
    reportError(error, {
      source: 'route-error-boundary',
      digest: error.digest,
    });
  }, [error]);

  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '60vh',
      padding: '2rem',
      textAlign: 'center',
    }}>
      <div style={{ maxWidth: 480 }}>
        <h1 style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>
          Etwas ist schiefgelaufen.
        </h1>
        <p style={{ color: 'var(--muted, #555)', marginBottom: '0.5rem' }}>
          Der Entwickler wurde automatisch informiert und schaut sich das an.
          Du kannst es gleich nochmal versuchen — oft klappt's beim zweiten Mal.
        </p>
        {error.digest && (
          <p style={{ color: 'var(--muted, #999)', fontSize: '0.85rem', marginBottom: '1.5rem', fontFamily: 'ui-monospace, monospace' }}>
            Referenz: {error.digest}
          </p>
        )}
        <div style={{ display: 'flex', gap: '0.5rem', justifyContent: 'center', marginTop: '1.5rem' }}>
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
            }}
          >
            Nochmal versuchen
          </button>
          <button
            onClick={() => (window.location.href = '/')}
            style={{
              padding: '0.5rem 1.25rem',
              background: 'transparent',
              color: 'var(--ink, #111)',
              border: '1px solid var(--line, #ccc)',
              borderRadius: '0.375rem',
              cursor: 'pointer',
              fontSize: '0.95rem',
            }}
          >
            Zur Startseite
          </button>
        </div>
      </div>
    </div>
  );
}
