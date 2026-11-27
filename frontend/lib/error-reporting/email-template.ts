// Kopieren nach: lib/error-reporting/email-template.ts
//
// Baut aus einem ErrorReportPayload eine strukturierte Debug-Mail.
// Layout ist "Wichtiges oben, Details unten" — scannbar in 10 Sekunden,
// scrollable wenn tief gegraben werden muss.

export type Breadcrumb = {
  t: number; // Timestamp (ms since epoch)
  type: 'click' | 'navigation' | 'console' | 'action' | 'network';
  category?: string;
  message: string;
  data?: Record<string, unknown>;
};

export type ErrorReportPayload = {
  error: {
    name: string;
    message: string;
    stack?: string;
    digest?: string; // Next.js fügt das bei Server-Errors an
  };
  url?: string;
  timestamp?: string; // ISO
  environment?: 'development' | 'preview' | 'production' | string;

  // User / Browser
  userAgent?: string;
  viewport?: { width: number; height: number };
  screen?: { width: number; height: number };
  referrer?: string;
  locale?: string;
  timezone?: string;
  connection?: string;

  // Optional wenn Auth verfügbar
  user?: {
    id?: string;
    email?: string;
    [key: string]: unknown;
  };

  // Interaktions-Historie
  breadcrumbs?: Breadcrumb[];

  // Wildcard — projektspezifischer Kontext
  // (z.B. { action: 'generate-pdf', templateId: '...', pageCount: 4 })
  context?: Record<string, unknown>;

  // Build-Info
  build?: {
    commitSha?: string;
    deployUrl?: string;
    version?: string;
  };
};

export function renderErrorEmail(
  payload: ErrorReportPayload,
  options: { appName: string },
): { subject: string; html: string; text: string } {
  const { appName } = options;
  const when = payload.timestamp ? new Date(payload.timestamp) : new Date();
  const shortMessage = truncate(payload.error.message, 80);

  // Subject aus newlines säubern: die message ist (über den öffentlichen
  // /api/report-error-Endpoint) angreifer-kontrolliert, CRLF im Subject könnte
  // sonst Header-Injection/seltsame Darstellung verursachen.
  const subject = `[ErrorReport] ${appName} — ${shortMessage}`.replace(/[\r\n]+/g, ' ');

  const html = buildHtml(payload, appName, when);
  const text = buildText(payload, appName, when);

  return { subject, html, text };
}

function buildHtml(payload: ErrorReportPayload, appName: string, when: Date): string {
  const sections: string[] = [];

  sections.push(section('Error', `
    <div style="font-family: ui-monospace, 'SF Mono', Menlo, monospace; font-size: 14px;">
      <div><strong>${escapeHtml(payload.error.name || 'Error')}</strong>: ${escapeHtml(payload.error.message)}</div>
      ${payload.error.digest ? `<div style="color: #666; margin-top: 4px;">digest: ${escapeHtml(payload.error.digest)}</div>` : ''}
    </div>
  `));

  sections.push(section('When & Where', `
    <table style="font-size: 14px; border-collapse: collapse;">
      <tr><td style="padding: 2px 12px 2px 0; color: #666;">URL</td><td style="padding: 2px 0;"><code>${escapeHtml(payload.url || '(unknown)')}</code></td></tr>
      <tr><td style="padding: 2px 12px 2px 0; color: #666;">Time</td><td style="padding: 2px 0;">${when.toISOString()} <span style="color: #666;">(${when.toLocaleString('de-DE', { timeZone: 'Europe/Berlin' })} Berlin)</span></td></tr>
      <tr><td style="padding: 2px 12px 2px 0; color: #666;">Env</td><td style="padding: 2px 0;">${escapeHtml(payload.environment || '(unknown)')}</td></tr>
      ${payload.build?.commitSha ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Commit</td><td style="padding: 2px 0;"><code>${escapeHtml(payload.build.commitSha.slice(0, 7))}</code></td></tr>` : ''}
      ${payload.build?.deployUrl ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Deploy</td><td style="padding: 2px 0;"><code>${escapeHtml(payload.build.deployUrl)}</code></td></tr>` : ''}
    </table>
  `));

  if (payload.error.stack) {
    sections.push(section('Stack Trace', `
      <pre style="background: #f5f5f5; padding: 12px; border-radius: 4px; overflow-x: auto; font-size: 12px; font-family: ui-monospace, 'SF Mono', Menlo, monospace; white-space: pre-wrap; word-break: break-word;">${escapeHtml(payload.error.stack)}</pre>
    `));
  }

  if (payload.context && Object.keys(payload.context).length > 0) {
    sections.push(section('Custom Context', `
      <pre style="background: #fffbeb; border-left: 3px solid #f59e0b; padding: 12px; border-radius: 4px; overflow-x: auto; font-size: 12px; font-family: ui-monospace, 'SF Mono', Menlo, monospace; white-space: pre-wrap; word-break: break-word;">${escapeHtml(safeStringify(payload.context))}</pre>
    `));
  }

  if (payload.user) {
    sections.push(section('User', `
      <pre style="background: #f5f5f5; padding: 12px; border-radius: 4px; font-size: 12px; font-family: ui-monospace, 'SF Mono', Menlo, monospace; white-space: pre-wrap;">${escapeHtml(safeStringify(payload.user))}</pre>
    `));
  }

  if (payload.breadcrumbs && payload.breadcrumbs.length > 0) {
    sections.push(section(`Breadcrumbs (${payload.breadcrumbs.length})`, renderBreadcrumbsHtml(payload.breadcrumbs)));
  }

  sections.push(section('Browser', `
    <table style="font-size: 13px; border-collapse: collapse;">
      <tr><td style="padding: 2px 12px 2px 0; color: #666;">User-Agent</td><td style="padding: 2px 0; word-break: break-all;">${escapeHtml(payload.userAgent || '(unknown)')}</td></tr>
      ${payload.viewport ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Viewport</td><td style="padding: 2px 0;">${num(payload.viewport.width)} × ${num(payload.viewport.height)}</td></tr>` : ''}
      ${payload.screen ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Screen</td><td style="padding: 2px 0;">${num(payload.screen.width)} × ${num(payload.screen.height)}</td></tr>` : ''}
      ${payload.locale ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Locale</td><td style="padding: 2px 0;">${escapeHtml(payload.locale)}</td></tr>` : ''}
      ${payload.timezone ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Timezone</td><td style="padding: 2px 0;">${escapeHtml(payload.timezone)}</td></tr>` : ''}
      ${payload.referrer ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Referrer</td><td style="padding: 2px 0;"><code>${escapeHtml(payload.referrer)}</code></td></tr>` : ''}
      ${payload.connection ? `<tr><td style="padding: 2px 12px 2px 0; color: #666;">Connection</td><td style="padding: 2px 0;">${escapeHtml(payload.connection)}</td></tr>` : ''}
    </table>
  `));

  return `<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>Error Report: ${escapeHtml(appName)}</title></head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; color: #111; max-width: 800px; margin: 0 auto; padding: 24px;">
  <div style="border-bottom: 2px solid #e5e5e5; padding-bottom: 12px; margin-bottom: 20px;">
    <div style="font-size: 12px; color: #666; text-transform: uppercase; letter-spacing: 0.5px;">Error Report — ${escapeHtml(appName)}</div>
    <div style="font-size: 18px; margin-top: 4px;"><strong>${escapeHtml(truncate(payload.error.message, 120))}</strong></div>
  </div>
  ${sections.join('\n')}
  <div style="margin-top: 32px; padding-top: 16px; border-top: 1px solid #e5e5e5; font-size: 12px; color: #888;">
    Automatically generated by nextjs-error-reporting. Reply to this mail — it goes nowhere useful.
  </div>
</body>
</html>`;
}

function renderBreadcrumbsHtml(breadcrumbs: Breadcrumb[]): string {
  const rows = breadcrumbs.map((b) => {
    const time = new Date(b.t).toISOString().slice(11, 23); // HH:MM:SS.mmm
    const color = crumbColor(b.type);
    const dataStr = b.data && Object.keys(b.data).length > 0 ? ` <span style="color: #888; font-size: 11px;">${escapeHtml(safeStringify(b.data, { maxLen: 200 }))}</span>` : '';
    return `<tr>
      <td style="padding: 4px 8px 4px 0; color: #888; font-family: ui-monospace, monospace; font-size: 11px; white-space: nowrap; vertical-align: top;">${time}</td>
      <td style="padding: 4px 8px 4px 0; vertical-align: top;"><span style="display: inline-block; padding: 1px 6px; background: ${color}; color: white; border-radius: 3px; font-size: 10px; text-transform: uppercase;">${escapeHtml(b.type)}</span></td>
      <td style="padding: 4px 0; font-size: 13px; word-break: break-word;">${escapeHtml(b.message)}${dataStr}</td>
    </tr>`;
  }).join('');

  return `<table style="width: 100%; border-collapse: collapse;">${rows}</table>`;
}

function crumbColor(type: Breadcrumb['type']): string {
  switch (type) {
    case 'click': return '#3b82f6';
    case 'navigation': return '#8b5cf6';
    case 'console': return '#f59e0b';
    case 'action': return '#10b981';
    case 'network': return '#ef4444';
    default: return '#6b7280';
  }
}

function buildText(payload: ErrorReportPayload, appName: string, when: Date): string {
  const parts: string[] = [];
  parts.push(`Error Report — ${appName}`);
  parts.push(`${payload.error.name}: ${payload.error.message}`);
  if (payload.error.digest) parts.push(`digest: ${payload.error.digest}`);
  parts.push('');
  parts.push(`URL: ${payload.url || '(unknown)'}`);
  parts.push(`Time: ${when.toISOString()}`);
  parts.push(`Env: ${payload.environment || '(unknown)'}`);
  if (payload.build?.commitSha) parts.push(`Commit: ${payload.build.commitSha.slice(0, 7)}`);
  parts.push('');

  if (payload.error.stack) {
    parts.push('--- Stack ---');
    parts.push(payload.error.stack);
    parts.push('');
  }

  if (payload.context && Object.keys(payload.context).length > 0) {
    parts.push('--- Custom Context ---');
    parts.push(safeStringify(payload.context));
    parts.push('');
  }

  if (payload.breadcrumbs?.length) {
    parts.push(`--- Breadcrumbs (${payload.breadcrumbs.length}) ---`);
    for (const b of payload.breadcrumbs) {
      const time = new Date(b.t).toISOString().slice(11, 23);
      const dataStr = b.data && Object.keys(b.data).length ? ` ${safeStringify(b.data, { maxLen: 200 })}` : '';
      parts.push(`${time} [${b.type}] ${b.message}${dataStr}`);
    }
    parts.push('');
  }

  return parts.join('\n');
}

function section(title: string, contentHtml: string): string {
  return `
    <div style="margin-top: 20px;">
      <h3 style="font-size: 14px; text-transform: uppercase; letter-spacing: 0.5px; color: #444; margin: 0 0 8px 0;">${escapeHtml(title)}</h3>
      ${contentHtml}
    </div>
  `;
}

function escapeHtml(input: string): string {
  return String(input)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Erzwingt eine endliche Zahl für die HTML-Ausgabe. viewport/screen sind zwar
// als number typisiert, kommen aber über den öffentlichen Endpoint als beliebiges
// JSON rein — ohne Coercion wäre `${payload.viewport.width}` ein HTML-Injection-Sink.
function num(value: unknown): number | string {
  return typeof value === 'number' && Number.isFinite(value) ? value : '?';
}

function truncate(input: string, max: number): string {
  if (!input) return '';
  if (input.length <= max) return input;
  return input.slice(0, max - 1) + '…';
}

function safeStringify(value: unknown, { maxLen = 4000 }: { maxLen?: number } = {}): string {
  try {
    const seen = new WeakSet();
    const json = JSON.stringify(
      value,
      (_key, val) => {
        if (typeof val === 'object' && val !== null) {
          if (seen.has(val)) return '[Circular]';
          seen.add(val);
        }
        if (typeof val === 'bigint') return val.toString() + 'n';
        if (typeof val === 'function') return `[Function ${val.name || 'anonymous'}]`;
        return val;
      },
      2,
    );
    return truncate(json ?? String(value), maxLen);
  } catch {
    return '(unserializable)';
  }
}
