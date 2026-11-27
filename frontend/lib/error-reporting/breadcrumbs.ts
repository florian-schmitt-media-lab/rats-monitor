// Kopieren nach: lib/error-reporting/breadcrumbs.ts
//
// Leichtgewichtiges Event-Log im Memory. Hält die letzten N Events vor,
// damit beim Fehler nachvollziehbar ist: "Was hat der User eigentlich gerade gemacht?"
//
// Design-Entscheidung: Keine externe Library (Sentry, rrweb), kein LocalStorage.
// Der Log lebt pro Tab im Memory — reicht völlig für "was ist in den letzten
// 30 Sekunden passiert". Bei Page-Reload ist er weg, aber nach einem Reload
// gibt's eh keinen interessanten Fehler-Kontext mehr.

import type { Breadcrumb } from './email-template';

const MAX_BREADCRUMBS = 30;

let buffer: Breadcrumb[] = [];

export function addBreadcrumb(
  type: Breadcrumb['type'],
  message: string,
  data?: Record<string, unknown>,
): void {
  buffer.push({ t: Date.now(), type, message, data });
  if (buffer.length > MAX_BREADCRUMBS) {
    buffer = buffer.slice(-MAX_BREADCRUMBS);
  }
}

export function getBreadcrumbs(): Breadcrumb[] {
  return [...buffer];
}

export function clearBreadcrumbs(): void {
  buffer = [];
}

// Install global listeners for automatic breadcrumb capture.
// Rückgabe ist eine Cleanup-Funktion (für React useEffect).
export function installBreadcrumbListeners(): () => void {
  if (typeof window === 'undefined') return () => {};

  const cleanups: Array<() => void> = [];

  // Clicks — element-selector + text
  const onClick = (e: MouseEvent) => {
    const target = e.target as HTMLElement | null;
    if (!target) return;
    const selector = describeElement(target);
    const text = extractText(target);
    addBreadcrumb('click', selector, text ? { text } : undefined);
  };
  window.addEventListener('click', onClick, { capture: true });
  cleanups.push(() => window.removeEventListener('click', onClick, { capture: true } as EventListenerOptions));

  // Navigation — pushState / popstate / replaceState
  const origPush = history.pushState;
  const origReplace = history.replaceState;
  history.pushState = function (...args) {
    addBreadcrumb('navigation', `push → ${String(args[2] ?? location.pathname)}`);
    return origPush.apply(this, args);
  };
  history.replaceState = function (...args) {
    addBreadcrumb('navigation', `replace → ${String(args[2] ?? location.pathname)}`);
    return origReplace.apply(this, args);
  };
  const onPop = () => addBreadcrumb('navigation', `back/forward → ${location.pathname}`);
  window.addEventListener('popstate', onPop);
  cleanups.push(() => {
    history.pushState = origPush;
    history.replaceState = origReplace;
    window.removeEventListener('popstate', onPop);
  });

  // Console errors/warns — wichtigster Breadcrumb-Typ,
  // oft ist DAS der Hinweis, der den Bug erklärt
  const origError = console.error;
  const origWarn = console.warn;
  console.error = function (...args) {
    addBreadcrumb('console', `error: ${args.map(stringifyArg).join(' ')}`.slice(0, 500));
    return origError.apply(this, args);
  };
  console.warn = function (...args) {
    addBreadcrumb('console', `warn: ${args.map(stringifyArg).join(' ')}`.slice(0, 500));
    return origWarn.apply(this, args);
  };
  cleanups.push(() => {
    console.error = origError;
    console.warn = origWarn;
  });

  // Failed fetches — optional aber sehr hilfreich
  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const url = typeof args[0] === 'string' ? args[0] : args[0] instanceof URL ? args[0].toString() : (args[0] as Request).url;
    try {
      const res = await origFetch.apply(this, args);
      if (!res.ok) {
        addBreadcrumb('network', `${res.status} ${res.statusText} — ${url}`);
      }
      return res;
    } catch (err) {
      addBreadcrumb('network', `FAILED — ${url}`, { error: String(err) });
      throw err;
    }
  };
  cleanups.push(() => { window.fetch = origFetch; });

  return () => cleanups.forEach((fn) => fn());
}

function describeElement(el: HTMLElement): string {
  const tag = el.tagName.toLowerCase();
  const id = el.id ? `#${el.id}` : '';
  const cls = typeof el.className === 'string' && el.className
    ? '.' + el.className.split(/\s+/).filter(Boolean).slice(0, 3).join('.')
    : '';
  const role = el.getAttribute('role');
  const aria = el.getAttribute('aria-label');
  const dataTest = el.getAttribute('data-testid');
  const extra = [
    role && `[role="${role}"]`,
    aria && `[aria-label="${truncate(aria, 30)}"]`,
    dataTest && `[data-testid="${dataTest}"]`,
  ].filter(Boolean).join('');
  return `${tag}${id}${cls}${extra}`;
}

function extractText(el: HTMLElement): string | undefined {
  const text = (el.textContent || '').trim();
  if (!text) return undefined;
  return truncate(text, 80);
}

function stringifyArg(arg: unknown): string {
  if (arg instanceof Error) return `${arg.name}: ${arg.message}`;
  if (typeof arg === 'string') return arg;
  try { return JSON.stringify(arg); } catch { return String(arg); }
}

function truncate(s: string, max: number): string {
  return s.length <= max ? s : s.slice(0, max - 1) + '…';
}
