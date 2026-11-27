// Rückwärtskompatibilität für geteilte Explorer-Links.
//
// Bis zum Umbau auf die vier Bereiche lag der Explorer auf „/". Sein kompletter
// Filterzustand spiegelt sich in der Query (s. lib/url-state.ts) und ist damit
// öffentliche Schnittstelle: In Feedback-Mails, Chats und Lesezeichen der
// Redaktion stehen Links wie `/?q=Windpark&stadt=Melle`. Seit „/" die
// Heute-Ansicht trägt, müssen die weiter funktionieren — sonst landet ein
// geteilter Rechercheschritt auf einer Seite, die von `q` nichts weiß.
//
// Die Umleitung steht als Regel in `next.config.ts`, nicht in der Seite: ein
// `await searchParams` in `app/page.tsx` machte „/" still zur dynamischen
// Route, jeder Aufruf der Startseite ein Server-Render über ~50 MB Index
// (bis 2026-09-24; gemessen 3,9 s kalt, 1,2 s warm). Die Regeln entstehen hier
// als reine Funktion, damit Vitest sie prüfen kann.

import { FILTER_PARAMS } from "./url-state";

/** Eine Regel im Format von `redirects()` in next.config.ts. */
export type AltLinkUmleitung = {
  source: "/";
  has: [{ type: "query"; key: string; value: string }];
  destination: "/explorer";
  permanent: false;
};

/**
 * Je Filter-Parameter eine Regel: „/" mit nicht-leerem `?<param>=` geht auf
 * den Explorer. Die Query reist bei einem Redirect von selbst mit
 * (node_modules/next/dist/docs/…/redirects.md), der Filterzustand bleibt also
 * vollständig erhalten.
 */
export function alteExplorerLinkUmleitungen(): AltLinkUmleitung[] {
  return FILTER_PARAMS.map((key) => ({
    source: "/",
    has: [{ type: "query", key, value: ".+" }],
    destination: "/explorer",
    permanent: false,
  }));
}
