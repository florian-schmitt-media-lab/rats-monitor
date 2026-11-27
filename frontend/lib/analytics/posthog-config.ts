// PostHog-Browser-Skript: wann es startet und womit (reine Logik, getestet).
//
// **Warum es das Skript neben dem Journal gibt.** Der nächtliche Export
// (`analytics_posthog.py`) liefert nur, was gezielt instrumentiert ist. Der Betreiber
// will möglichst viel erfassen, um später auszuwerten (2026-09-23): Klicks,
// Rage-/Dead-Clicks, Gerät, Sitzungen, Fehler und Session Replay mit
// maskierten Eingaben. Das kann nur ein Skript im Browser.
//
// **Seitenaufrufe kommen weiter NUR aus dem Journal.** Sonst zählten sie
// doppelt, und die Historie seit August bliebe mit der neuen Zählung
// unvergleichbar. Die Verbindung zur Sitzung stellt der Tracker her: er stempelt
// jedes Journal-Ereignis mit der PostHog-Sitzung (`registriereSitzungsquelle`).

/** Eigener Pfad für den Reverse-Proxy (`lib/analytics/kanal.ts`). Kein Wort
 *  aus Adblock-Filterlisten, sonst gingen Daten gerade der Redaktions-Rechner
 *  mit Blocker verloren. */
export const KANAL_PFAD = "/kanal";

/** Klasse für jedes Element, das Name oder Adresse des Angemeldeten zeigt:
 *  posthog-js blendet es in Replay UND Autocapture aus. Ohne sie lägen Klarname
 *  und Adresse bei PostHog neben dem Pseudonym. Eingabefelder deckt
 *  `maskAllInputs` ab; `replay-privat.test.ts` findet vergessene Stellen. */
export const PRIVAT = "ph-no-capture";

/** Der Admin-Bereich hinter dem Passwort-Gate (s. `NUR_MIT_PASSWORT` in
 *  `proxy.ts`) plus dessen Anmeldeseite. `/feedback` zeigt Namen, Adressen und
 *  Freitext ANDERER Redakteure, `/statistik/protokoll` deren Suchbegriffe: davon
 *  geht nichts zu PostHog, weder als Klick noch als Aufzeichnung. */
const ADMIN_PFADE = ["/feedback", "/statistik", "/login"];

export function istAdminPfad(pfad: string): boolean {
  return ADMIN_PFADE.some((p) => pfad === p || pfad.startsWith(`${p}/`));
}

/** `before_send`: verwirft JEDES Ereignis (auch `$snapshot` der Aufzeichnung),
 *  solange der Browser im Admin-Bereich steht. Greift, wenn jemand aus der App
 *  heraus dorthin navigiert, nachdem das Skript schon läuft. Beim Test-Konto
 *  bekommt jedes Ereignis `testkonto: true`; der Test-Filter des
 *  PostHog-Projekts blendet es damit in allen Auswertungen aus. */
export function vorDemSenden<T>(pfad: string, ev: T, testkonto = false): T | null {
  if (istAdminPfad(pfad)) return null;
  if (!testkonto || !ev || typeof ev !== "object") return ev;
  const e = ev as { properties?: Record<string, unknown> };
  return { ...ev, properties: { ...(e.properties ?? {}), testkonto: true } };
}

/** URL-Schalter, mit dem eine Browser-Abnahme PostHog für das Test-Konto
 *  ausdrücklich einschaltet (sonst läuft für das Konto nichts). */
export const TEST_SCHALTER = "posthog-test";

/** Ist der Schalter an? Aus der URL (`merken`: für den Tab in den
 *  sessionStorage schreiben, damit weitere Seitenaufrufe ihn behalten) oder
 *  aus dem Gemerkten. */
export function testSchalterAn(search: string, gemerkt: string | null): { an: boolean; merken: boolean } {
  const inUrl = new URLSearchParams(search).has(TEST_SCHALTER);
  if (inUrl) return { an: true, merken: true };
  return { an: gemerkt === "1", merken: false };
}

export type StartLage = {
  pfad: string;
  key: string;
  pseudonym: string | null;
  ausgeschlossen: boolean;
  optedOut: boolean;
  erlaubt: boolean;
  /** Test-Konto der Browser-Abnahme (`nutzung.testkonto`). */
  testkonto: boolean;
  /** `?posthog-test` in diesem Tab gesetzt (`testSchalterAn`). */
  testSchalter: boolean;
};

/** Startet das Skript? Nur für Angemeldete mit Pseudonym, nie für Konten der
 *  Ausschlussliste, nie bei Opt-out, nur in Production (`erlaubt`). Einzige
 *  Ausnahme vom Ausschluss: das Test-Konto mit ausdrücklichem Schalter. */
export function darfStarten(l: StartLage): boolean {
  const zaehlt = !l.ausgeschlossen || (l.testkonto && l.testSchalter);
  return Boolean(l.key && l.pseudonym && zaehlt && !l.optedOut && l.erlaubt
    && !istAdminPfad(l.pfad));
}

/** Die Init-Optionen. `pseudonym` ist schon beim ersten Ereignis die Identität. */
export function initOptionen(pseudonym: string, { testkonto = false }: { testkonto?: boolean } = {}) {
  return {
    api_host: KANAL_PFAD,
    ui_host: "https://eu.posthog.com",
    capture_pageview: false,
    capture_pageleave: false,
    autocapture: true,
    capture_dead_clicks: true,
    capture_exceptions: true,
    // Web Vitals als `$web_vitals`, im Vollbündel enthalten. Lokal gesetzt,
    // damit nicht der Schalter im PostHog-Projekt entscheidet. TTFB und die
    // Wege der Redaktion misst `ladezeit.ts`.
    capture_performance: {
      web_vitals: true,
      web_vitals_allowed_metrics: ["LCP", "INP", "CLS", "FCP"] as ("LCP" | "INP" | "CLS" | "FCP")[],
    },
    person_profiles: "identified_only" as const,
    // localStorage statt Cookie: ein Cookie läge sonst auf der ganzen Domain
    // example.org und ginge an jede andere App dort mit.
    persistence: "localStorage" as const,
    // Alles steckt im Bundle (`module.full.no-external`); nichts wird zur
    // Laufzeit von PostHog nachgeladen.
    disable_external_dependency_loading: true,
    disable_surveys: true,
    session_recording: { maskAllInputs: true },
    before_send: <T>(ev: T): T | null =>
      vorDemSenden(typeof window === "undefined" ? "" : window.location.pathname, ev, testkonto),
    bootstrap: { distinctID: pseudonym, isIdentifiedID: true },
  };
}
